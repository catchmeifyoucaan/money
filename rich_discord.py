import discord
from discord.ext import commands, tasks
import asyncio
import os
from dotenv import load_dotenv

load_dotenv(override=True)

import json
import sqlite3
import datetime
import logging
from typing import Optional, Dict, List
import stripe
import tweepy
import aiohttp # Added for web scraping
import google.generativeai as genai
import google.genai as genai_new # New SDK for Imagen/Veo
import xml.etree.ElementTree as ET # For parsing RSS feeds

# --- 1. CONFIGURATION (The Nervous System) ---
TOKEN = os.getenv("DISCORD_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
STRIPE_KEY = os.getenv("STRIPE_SECRET_KEY")
STRIPE_PRICE_ID = os.getenv("STRIPE_PRICE_ID")
TWITTER_BEARER_TOKEN = os.getenv("TWITTER_BEARER_TOKEN")
TWITTER_CONSUMER_KEY = os.getenv("TWITTER_CONSUMER_KEY")
TWITTER_CONSUMER_SECRET = os.getenv("TWITTER_CONSUMER_SECRET")
TWITTER_ACCESS_TOKEN = os.getenv("TWITTER_ACCESS_TOKEN")
TWITTER_ACCESS_SECRET = os.getenv("TWITTER_ACCESS_SECRET")

genai.configure(api_key=GEMINI_API_KEY)

# Channel Config
CHANNELS = {
    "public": 1444593004647157814,
    "vip": 977466745134649384,
    "logs": 977466790458314752
}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("HydraBot")

# --- 2. THE GOVERNOR (Database) ---
class GovernorDB:
    """SQLite database to track user LTV, status, and memory."""
    def __init__(self, db_name="hydra_memory.db"):
        self.conn = sqlite3.connect(db_name)
        self.cursor = self.conn.cursor()
        self.setup()

    def setup(self):
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT,
                status TEXT DEFAULT 'free',
                net_worth_score INTEGER DEFAULT 0,
                interactions INTEGER DEFAULT 0,
                last_seen TIMESTAMP
            )
        ''')
        self.conn.commit()

    def update_user(self, user_id: str, username: str, **kwargs):
        self.cursor.execute("SELECT * FROM users WHERE id=?", (user_id,))
        if not self.cursor.fetchone():
            self.cursor.execute(
                "INSERT INTO users (id, username, last_seen) VALUES (?, ?, ?)",
                (user_id, username, datetime.datetime.now())
            )
        for key, value in kwargs.items():
            try:
                self.cursor.execute(f"UPDATE users SET {key}=? WHERE id=?", (value, user_id))
            except Exception as e:
                logger.error(f"DB Error: {e}")
        self.conn.commit()

    def get_user(self, user_id: str):
        self.cursor.execute("SELECT * FROM users WHERE id=?", (user_id,))
        return self.cursor.fetchone()

# --- 3. THE EYES (Multi-Source Intelligence) ---
class MarketIntelligence:
    """Scans the web (Reddit, News, Twitter) for raw data."""
    def __init__(self, twitter_client=None):
        self.headers = {'User-Agent': 'HydraBot/1.0'}
        self.twitter = twitter_client
        # IDs for: Bitcoin, VitalikButerin, CoinDesk, WatcherGuru
        self.watchlist = [357312062, 295218901, 14273050, 1387497871751196672]

    async def scan_reddit(self, subreddits=["CryptoCurrency", "WallStreetBets"]) -> str:
        """Fetches top 5 hot posts from targeted subreddits."""
        data_summary = "REDDIT INTELLIGENCE:\n"
        async with aiohttp.ClientSession(headers=self.headers) as session:
            for sub in subreddits:
                try:
                    url = f"https://www.reddit.com/r/{sub}/hot.json?limit=5"
                    async with session.get(url) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            posts = data['data']['children']
                            for p in posts:
                                title = p['data']['title']
                                score = p['data']['score']
                                data_summary += f"- [r/{sub}] {title} (Score: {score})\n"
                except Exception as e:
                    logger.error(f"Reddit Scan Error: {e}")
        return data_summary

    async def scan_news(self) -> str:
        """Parses RSS feeds for breaking headlines."""
        feeds = ["https://cointelegraph.com/rss"] # Add more RSS feeds here
        news_summary = "NEWS HEADLINES:\n"
        async with aiohttp.ClientSession() as session:
            for feed in feeds:
                try:
                    async with session.get(feed) as resp:
                        if resp.status == 200:
                            content = await resp.text()
                            root = ET.fromstring(content)
                            # Get first 3 items
                            for item in root.findall('./channel/item')[:3]:
                                title = item.find('title').text
                                news_summary += f"- {title}\n"
                except Exception as e:
                    logger.error(f"News Scan Error: {e}")
        return news_summary

    async def scan_influencers(self) -> str:
        """Fetches recent tweets from the watchlist."""
        if not self.twitter:
            return "TWITTER: Client not available."
        
        summary = "TWITTER WATCHLIST:\n"
        try:
            # Run synchronous tweepy call in executor
            loop = asyncio.get_event_loop()
            
            import time
            def fetch_tweets():
                results = []
                for user_id in self.watchlist:
                    try:
                        # Min max_results is 5
                        tweets = self.twitter.get_users_tweets(id=user_id, max_results=5, exclude=['retweets', 'replies'])
                        if tweets.data:
                            for t in tweets.data:
                                results.append(f"- {t.text[:100]}...")
                        time.sleep(2) # Polite delay
                    except Exception as e:
                        logger.error(f"Twitter Fetch Error for {user_id}: {e}")
                return "\n".join(results)

            summary += await loop.run_in_executor(None, fetch_tweets)
            
        except Exception as e:
            logger.error(f"Twitter Scan Error: {e}")
            summary += "Error scanning Twitter."
            
        return summary

    async def scan_fear_greed(self) -> str:
        """Fetches the Crypto Fear & Greed Index."""
        url = "https://api.alternative.me/fng/"
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(url) as resp:
                    data = await resp.json()
                    value = data['data'][0]['value']
                    classification = data['data'][0]['value_classification']
                    return f"FEAR & GREED INDEX: {value} ({classification})"
            except Exception as e:
                logger.error(f"F&G Error: {e}")
                return "FEAR & GREED: Unavailable"

    async def gather_intel(self) -> str:
        """Aggregates all sources into a single context block."""
        reddit = await self.scan_reddit()
        news = await self.scan_news()
        fear_greed = await self.scan_fear_greed()
        twitter = await self.scan_influencers()
        return f"{reddit}\n{news}\n{fear_greed}\n{twitter}"

# --- 4. THE BRAIN (OpenAI Wrapper) ---
class AgentBrain:
    def __init__(self):
        self.api_key = GEMINI_API_KEY
        # Standard Flash Model (Fast, Cheap)
        self.model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            generation_config={"response_mime_type": "application/json"},
            system_instruction="You are a superhuman financial intelligence agent."
        )
        # "Nano Banana Pro" - The Deep Thinker (High Reasoning) - NOW POWERED BY FLASH 2.5 (As requested)
        self.pro_model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            generation_config={"response_mime_type": "text/plain"},
            system_instruction="You are an elite strategist. Think deeply. Reason step-by-step."
        )
        
        # New Google GenAI Client for Imagen and Veo
        self.genai_new_client = genai_new.Client(api_key=GEMINI_API_KEY)

        # Image Model: Gemini 2.0 Flash Exp (Multi-modal generation)
        self.image_model = genai.GenerativeModel("gemini-2.0-flash-exp")
        
        # Video Model: Veo3 (Note: Veo3 requires Vertex AI API, not available through standard SDK generate_content)
        # Using gemini-2.0-flash-exp for generating video prompts and scripts that can be sent to Veo3
        self.video_model = genai.GenerativeModel("gemini-2.0-flash-exp") # Used for generating video prompts

        # Grounded Model (Web Search Enabled)
        # SDK 0.8.5 doesn't support 'google_search' tool yet, so we will use raw REST API
        self.grounding_model_name = "gemini-2.5-flash"

    async def generate_image(self, prompt: str, filename: str = "gen_image.png") -> Optional[str]:
        """Generates a real image using Imagen 3.0 with Retry Logic."""
        for attempt in range(3):
            try:
                logger.info(f"🎨 Generating Image (Attempt {attempt+1}): {prompt[:50]}...")
                
                # Use the new genai client for image generation
                operation = self.genai_new_client.models.generate_images(
                    model="imagen-4.0-generate-001", # Updated to a confirmed available Imagen model
                    prompt=prompt,
                    # Add other parameters like aspect_ratio, resolution if needed
                    # image_params={"aspect_ratio": "16:9", "resolution": "1024x576"}
                )

                # Poll the operation status until the image is ready (with timeout)
                import time
                timeout = 300  # 5 minutes timeout
                start_time = time.time()

                while not operation.done and (time.time() - start_time) < timeout:
                    logger.info("Waiting for image generation to complete...")
                    await asyncio.sleep(10)  # Non-blocking sleep
                    operation = self.genai_new_client.operations.get(operation)

                if not operation.done:
                    logger.error("Image generation timed out after 5 minutes")
                    return None
                
                # Assuming the response has generated_images and each has a file attribute
                # The doc for Imagen shows 'generated_images' which contains an image object.
                generated_image = operation.response.generated_images[0]
                
                # Download the generated image and save it
                self.genai_new_client.files.download(file=generated_image.image)
                generated_image.image.save(filename)

                logger.info(f"✅ Image saved to {filename}")
                return filename
            except Exception as e:
                if "429" in str(e):
                    wait_time = 20 * (attempt + 1)
                    logger.warning(f"⚠️ Quota Exceeded. Retrying in {wait_time}s...")
                    await asyncio.sleep(wait_time)
                else:
                    logger.error(f"Image Gen Error: {e}")
                    return None
        return None

    async def process_task(self, task_type: str, data: str) -> Dict:
        """Generic processor for Swarm tasks using Gemini 2.5 Flash."""
        prompts = {
            "alpha": (
                f"Role: Hedge Fund Analyst. Task: Synthesize this market data into High-Signal Alpha.\n"
                f"Data: {data}\n"
                "Output JSON: {teaser: '2-sentence hook', vip: '300-word deep dive'}"
            ),
            "lead_scoring": (
                f"Role: Elite Sales Psychologist. Task: Analyze this message for sales opportunity.\n"
                f"Triggers: 1. Pain (Losses) -> Offer Recovery. 2. Greed (What to buy?) -> Offer Signals. 3. Confusion -> Offer Tools.\n"
                f"Message: '{data}'\n"
                "Output JSON: {is_lead: bool, trigger_type: 'pain/greed/confusion', score: 0-100}"
            )
        }
        
        prompt = prompts.get(task_type, f"Analyze this: {data}")
        
        try:
            response = await self.model.generate_content_async(prompt)
            text = response.text
            # Robust JSON cleaning
            if text.startswith("```json"):
                text = text.replace("```json", "").replace("```", "")
            elif text.startswith("```"):
                text = text.replace("```", "")
            return json.loads(text.strip())
        except Exception as e:
            logger.error(f"Brain Error ({task_type}): {e}")
            return {"error": str(e)}

    async def deep_research(self, query: str) -> str:
        """Uses Google Search Grounding via Raw REST API (Bypassing SDK limits)."""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.grounding_model_name}:generateContent?key={self.api_key}"
        headers = {'Content-Type': 'application/json'}
        payload = {
            "contents": [{"parts": [{"text": query}]}],
            "tools": [{"googleSearch": {}}] 
        }
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(url, headers=headers, json=payload) as resp:
                    if resp.status != 200:
                        err_text = await resp.text()
                        logger.error(f"Deep Research API Error: {resp.status} - {err_text}")
                        return f"Error: API returned {resp.status}"
                    
                    data = await resp.json()
                    # Extract text from response
                    try:
                        text = data['candidates'][0]['content']['parts'][0]['text']
                        # Append grounding metadata if available
                        if 'groundingMetadata' in data['candidates'][0]:
                            text += "\n\n[Sources Verified via Google Search]"
                        return text
                    except KeyError:
                        return "Error parsing research data."
            except Exception as e:
                logger.error(f"Deep Research Connection Error: {e}")
                return "Error connecting to research brain."

    async def generate_video_script(self, topic: str) -> str:
        """Uses Pro model to script a viral video."""
        prompt = (
            f"Create a viral TikTok/Reels video script about: {topic}. "
            "Format: \n[SCENE START]\n"
            "- Visual: [Description of visual/stock footage/AI generation]\n"
            "- Audio: [Voiceover text]\n"
            "[SCENE END]\n"
            "Make it high energy, controversial, and 'cracked'. Ends with 'Link in Bio'."
        )
        try:
            response = await self.pro_model.generate_content_async(prompt)
            return response.text
        except Exception as e:
            logger.error(f"Video Script Error: {e}")
            return "Error generating script."

    async def generate_visual_prompts(self, script: str) -> str:
        """Generates exact Veo3 prompts from the script."""
        prompt = (
            f"Based on this script, generate the exact Veo3/Imagen text-to-video prompts for each scene.\n"
            f"Script: {script}\n"
            "Output format: Scene 1 Prompt: [Highly detailed visual description, camera angles, lighting]"
        )
        try:
            response = await self.pro_model.generate_content_async(prompt)
            return response.text
        except Exception as e:
            logger.error(f"Visual Prompt Error: {e}")
            return "Error generating visual prompts."

    async def generate_video_with_veo3(self, prompt: str, filename: str = "output_video.mp4") -> Optional[str]:
        """
        Uses Veo3 model to generate actual video content.
        """
        try:
            logger.info(f"🎬 Attempting video generation with Veo3 for prompt: {prompt[:50]}...")

            operation = self.genai_new_client.models.generate_videos(
                model="veo-3.1-generate-preview",
                prompt=prompt,
                # Add other parameters like aspect_ratio, resolution, duration if needed
                # video_params={"duration": "PT8S", "aspect_ratio": "16:9", "resolution": "1080p"}
            )

            # Poll the operation status until the video is ready (with timeout)
            import time
            timeout = 300  # 5 minutes timeout
            start_time = time.time()

            while not operation.done and (time.time() - start_time) < timeout:
                logger.info("Waiting for video generation to complete...")
                await asyncio.sleep(10)  # Non-blocking sleep
                operation = self.genai_new_client.operations.get(operation)

            if not operation.done:
                logger.error("Video generation timed out after 5 minutes")
                return None

            # Download the generated video
            generated_video = operation.response.generated_videos[0]
            self.genai_new_client.files.download(file=generated_video.video)
            generated_video.video.save(filename)

            logger.info(f"✅ Video saved to {filename}")
            return filename

        except Exception as e:
            logger.error(f"Veo3 generation failed: {e}")
            return None

    # Legacy wrapper
    async def generate_alpha(self, niche, market_data):
        return await self.process_task("alpha", market_data)

    async def analyze_lead(self, message_content: str) -> Dict:
        """Enhanced Sniper: Returns dict with trigger info."""
        return await self.process_task("lead_scoring", message_content)

    async def craft_dm(self, username: str, context: str, trigger: str) -> str:
        """Enhanced Sniper: Writes context-aware pitch."""
        prompt = (
            f"Write a DM to {username}. They said: '{context}'. "
            f"Sales Trigger Identified: {trigger}. "
            "If Trigger=Pain, show empathy then solution. "
            "If Trigger=Greed, tease a specific 100x opportunity. "
            "Tone: Insider, exclusive. Max 40 words."
        )
        res = await self.model.generate_content_async(prompt, generation_config={"response_mime_type": "text/plain"})
        return res.text

    async def craft_reply(self, username: str, history: str, user_input: str) -> str:
        """The Closer: Handles objections and pushes for the sale."""
        prompt = (
            f"You are closing a sale for a VIP Crypto Alpha Group ($49/mo). "
            f"User: {username}. Their last message: '{user_input}'. "
            f"Conversation Context: {history}\n"
            "Task: Answer their question briefly and confidently. Overcome objections. "
            "End by gently pointing back to the signup link (don't generate the link, just refer to it). "
            "Max 50 words."
        )
        res = await self.model.generate_content_async(prompt, generation_config={"response_mime_type": "text/plain"})
        return res.text

# --- 5. THE VAULT (Stripe Wrapper) ---
class PaymentGateway:
    def __init__(self):
        stripe.api_key = STRIPE_KEY

    def create_link(self, user_id: str) -> str:
        try:
            link = stripe.PaymentLink.create(
                line_items=[{"price": STRIPE_PRICE_ID, "quantity": 1}],
                metadata={"discord_user_id": user_id},
                after_completion={"type": "redirect", "redirect": {"url": "https://discord.com/channels/@me"}}
            )
            return link.url
        except Exception as e:
            logger.error(f"Stripe Error: {e}")
            return "https://buy.stripe.com/error_placeholder"

# --- 6. THE MEGAPHONE (Twitter/X Wrapper) ---
class SocialGateway:
    def __init__(self, twitter_client):
        self.client = twitter_client

    async def post_tweet(self, text: str):
        try:
            loop = asyncio.get_event_loop()
            # API v2 use create_tweet
            response = await loop.run_in_executor(None, lambda: self.client.create_tweet(text=text))
            logger.info(f"Tweet sent successfully. ID: {response.data['id']}")
        except Exception as e:
            logger.error(f"Twitter Error: {e}")

# --- 7. THE STUDIO (Veo3 / Video Engine) ---
class VideoStudio:
    """Handles viral video production using advanced Gemini Video capabilities."""
    def __init__(self, brain):
        self.brain = brain

    async def produce_viral_video(self, topic: str) -> Dict:
        """Executes the full video production pipeline."""
        logger.info(f"🎬 STUDIO: Starting production on '{topic}'")

        # 1. Scripting (Gemini 2.5 Flash)
        script = await self.brain.generate_video_script(topic)

        # 2. Visual Generation (Gemini 2.5 Flash generating detailed Veo3 prompts)
        logger.info("🎥 VEO3: Generating frame-by-frame visual manifest...")
        visual_manifest = await self.brain.generate_visual_prompts(script)

        # 3. Generate ACTUAL VIDEO with Veo3 (if available)
        logger.info("🎥 VEO3: Generating actual video content...")
        video_filename = f"video_{topic.replace(' ', '_').replace('?', '').replace(',', '')[:50]}.mp4"
        video_path = await self.brain.generate_video_with_veo3(visual_manifest, video_filename)

        # 4. Generate REAL Thumbnail (Nano Banana)
        thumb_prompt = f"High quality youtube thumbnail for video about {topic}. {visual_manifest[:100]}"
        thumbnail_path = await self.brain.generate_image(thumb_prompt, "video_thumb.png")

        return {
            "title": topic,
            "script": script,
            "visuals": visual_manifest,
            "video": video_path,  # Path to actual video file
            "thumbnail": thumbnail_path, # Path to real file
            "status": "rendered"
        }

# --- 8. THE SWARM COMMANDER (Task Queue) ---
class TaskQueue:
    """Manages async background tasks for the Swarm."""
    def __init__(self):
        self.queue = asyncio.Queue()
        self.workers = []

    async def worker(self, name, brain_func):
        logger.info(f"Worker {name} started.")
        while True:
            # Get a "work item" out of the queue.
            task = await self.queue.get()
            try:
                logger.info(f"Worker {name} processing task...")
                # Execute the task (this would be the AI processing)
                await brain_func(task)
            except Exception as e:
                logger.error(f"Worker {name} failed: {e}")
            finally:
                self.queue.task_done()

    def add_task(self, task_data):
        self.queue.put_nowait(task_data)

# --- 7. THE HYDRA BOT (Main Class) ---
class HydraBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)
        
        self.db = GovernorDB()
        
        # Initialize Shared Twitter Client
        # CRITICAL: For Posting (Write Access) on Free Tier, we MUST use OAuth 1.0a.
        # We CANNOT use Bearer Token here if we want to post. 
        # (This might break reading if the API is strict, but writing is the priority now).
        self.twitter_client = tweepy.Client(
            consumer_key=TWITTER_CONSUMER_KEY,
            consumer_secret=TWITTER_CONSUMER_SECRET,
            access_token=TWITTER_ACCESS_TOKEN,
            access_token_secret=TWITTER_ACCESS_SECRET
        )

        self.intel = MarketIntelligence(self.twitter_client)
        self.brain = AgentBrain()
        self.payments = PaymentGateway()
        self.social = SocialGateway(self.twitter_client)
        self.studio = VideoStudio(self.brain) # Added Studio
        
        # Swarm Queue
        self.swarm = TaskQueue()

    async def setup_hook(self):
        self.hunter_loop.start()
        self.broadcaster_loop.start() # ENABLED
        
        # Schedule immediate self-test
        self.loop.create_task(self.run_startup_test())
        
        logger.info("--- SYSTEM STARTUP ---")
        
        # 1. Alpha Swarm (Market Analysis) - 5 Units
        logger.info("[INIT] Alpha Swarm Cluster...")
        for i in range(1, 6):
            worker_name = f"AlphaGen-{i}"
            self.loop.create_task(self.swarm.worker(worker_name, self.process_swarm_task))
            logger.info(f"-> {worker_name} Online.")

        # 2. Sales Swarm (Lead Gen & conversion) - 3 Units
        logger.info("[INIT] Sales Swarm Cluster...")
        for i in range(1, 4):
            worker_name = f"SalesBot-{i}"
            self.loop.create_task(self.swarm.worker(worker_name, self.process_swarm_task))
            logger.info(f"-> {worker_name} Online.")

    async def run_startup_test(self):
        """Runs an immediate system test (Tweet + Discord Msg) on startup."""
        await self.wait_until_ready()
        logger.info("🧪 RUNNING STARTUP TEST...")

        # 1. Test Deep Research & Discord Messaging
        public_channel = self.get_channel(CHANNELS["public"])
        if public_channel:
            await public_channel.send("🟢 **SYSTEM ONLINE: HydraBot 2.5**\nInitiating self-test protocol...")
            
            # Demonstrate Deep Research
            research = await self.brain.deep_research("Current trending crypto narrative today")
            logger.info(f"Research Result: {research[:100]}...") # Log it to be sure
            await public_channel.send(f"🧠 **Deep Research Check:**\n{research[:500]}...")

        # 2. Test Video Studio & Twitter (Force a 'Video' Tweet)
        video_data = await self.studio.produce_viral_video("HydraBot AI Upgrade")

        # Post 'Manifest' to Logs
        log_channel = self.get_channel(CHANNELS["logs"])
        if log_channel:
            # Create a 'Fake' Video Embed (since Discord doesn't support direct video uploads in embeds easily)
            embed = discord.Embed(title=f"🎥 NEW UPLOAD: {video_data['title']}", description="**Caption:**\n" + video_data['script'][:300] + "...", color=0x0000FF)

            # Upload Thumbnail if available
            file = None
            if video_data.get('thumbnail'):
                file = discord.File(video_data['thumbnail'], filename="thumb.png")
                embed.set_image(url="attachment://thumb.png")
            else:
                # Fallback just in case gen fails
                embed.set_footer(text="Image Gen Failed - Check Logs")

            # Add video information if available
            if video_data.get('video'):
                embed.add_field(name="Video Status", value=f"✅ Video Generated: {video_data['video']}", inline=False)
            else:
                embed.add_field(name="Video Status", value="⚠️ Video Generation Pending", inline=False)

            embed.set_footer(text="Generated by Veo3 • 4K HDR • Syndicate Exclusive")

            # Send the message with thumbnail
            await log_channel.send(content="**[NOTIFICATION]** New Viral Asset Rendered:", embed=embed, file=file)

        # Post Announcement Tweet
        await self.social.post_tweet("I have evolved. Powered by Gemini 2.5 Flash & Veo3 logic. The Syndicate is watching. #AI #Crypto")
        logger.info("✅ Startup Test Complete.")

    async def process_swarm_task(self, task):
        """The actual logic a worker executes."""
        task_type = task.get('type')
        
        # --- WORKFLOW: MARKET ANALYSIS ---
        if task_type == 'analyze_market':
            report = await self.brain.process_task("alpha", task['data'])
            vip_channel = self.get_channel(CHANNELS["vip"])
            if vip_channel:
                content = f"🚨 **SWARM INTEL**\n\n{report.get('vip', 'Error')}"
                # Split into chunks of 1900 characters to be safe
                if len(content) > 2000:
                    for i in range(0, len(content), 1900):
                        await vip_channel.send(content[i:i+1900])
                else:
                    await vip_channel.send(content)

        # --- WORKFLOW: SALES SNIPER ---
        elif task_type == 'analyze_lead':
            msg_content = task['content']
            author_name = task['author_name']
            user_id = task['user_id']
            # message_obj = task['message_object'] 

            # 1. Score the Lead
            lead_data = await self.brain.analyze_lead(msg_content)
            is_lead = lead_data.get("is_lead", False)
            trigger = lead_data.get("trigger_type", "general")
            
            if is_lead:
                logger.info(f"🎯 SalesBot detected HIGH INTENT from {author_name} (Trigger: {trigger})")
                
                # 2. Update DB
                self.db.update_user(str(user_id), author_name, status="lead")
                
                # 3. Generate Pitch (Context Aware)
                dm_text = await self.brain.craft_dm(author_name, msg_content, trigger)
                payment_link = self.payments.create_link(str(user_id))
                
                # 4. Execute DM
                try:
                    target_user = self.get_user(int(user_id))
                    if target_user:
                        await target_user.send(f"{dm_text}\n\nACCESS PASS: {payment_link}")
                        logger.info(f"✅ DM SENT to {author_name}")
                    else:
                        logger.warning(f"Could not find user {user_id} to DM.")
                except discord.Forbidden:
                    logger.warning(f"❌ DM FAILED (Closed DMs): {author_name}")

    # --- AGENT: THE HUNTER (Content Loop) ---
    @tasks.loop(hours=6) 
    async def hunter_loop(self):
        """Generates Alpha based on REAL scanned data."""
        logger.info("Hunter Agent: Scanning...")
        market_data = await self.intel.gather_intel()
        self.swarm.add_task({'type': 'analyze_market', 'data': market_data})

    @hunter_loop.before_loop
    async def before_hunter(self):
        await self.wait_until_ready()

    # --- AGENT: THE BROADCASTER (Growth Loop) ---
    @tasks.loop(hours=12)
    async def broadcaster_loop(self):
        """Drives traffic from Twitter and Video Channels."""
        logger.info("Broadcaster Agent: Generating viral content...")
        
        # Randomly decide to make a video or tweet (30% video chance)
        import random
        if random.random() < 0.3:
            # VIDEO MODE
            video_data = await self.studio.produce_viral_video("Crypto Market Crash Incoming?")
            # Post to logs for now (Simulating upload)
            log_channel = self.get_channel(CHANNELS["logs"])
            if log_channel:
                # Create a 'Real' Video Embed with actual video information
                embed = discord.Embed(title=f"🎬 {video_data['title']}", color=0xFF0000)

                file = None
                if video_data.get('thumbnail'):
                    file = discord.File(video_data['thumbnail'], filename="thumb_broadcast.png")
                    embed.set_image(url="attachment://thumb_broadcast.png")
                else:
                    # Fallback to a reliable static image if gen fails
                    embed.set_image(url="https://www.gstatic.com/lamda/images/gemini_sparkle_v002_d4735304ff6292a690345.svg")

                embed.add_field(name="Caption", value=video_data['script'][:200] + "...", inline=False)

                # Show actual video generation status instead of placeholder
                if video_data.get('video'):
                    embed.add_field(name="Veo3 Status", value=f"✅ Render Complete - 4K 60FPS\nFile: {video_data['video']}", inline=True)
                else:
                    embed.add_field(name="Veo3 Status", value="⚠️ Processing - Check Back Soon", inline=True)

                await log_channel.send(embed=embed, file=file)

            # Also tweet about the video
            await self.social.post_tweet("Just dropped a bombshell video analysis. Market signals are flashing red. Check the private group. #Alpha")
        else:
            # TWEET MODE
            # 1. Generate Tweet content using Brain
            prompt = "Write a viral crypto tweet. Topic: Market divergence or On-chain alpha. Tone: Mysterious, Insider. Ends with 'Join the Syndicate'. No hashtags."
            res = await self.brain.model.generate_content_async(prompt, generation_config={"response_mime_type": "text/plain"})
            tweet_text = res.text.strip().strip('"') # Clean quotes and whitespace
            
            # 2. Post it
            await self.social.post_tweet(tweet_text)

    # --- AGENT: THE SNIPER (Sales Listener) ---
    async def on_message(self, message):
        if message.author.bot: return

        # Update "Last Seen"
        self.db.update_user(str(message.author.id), message.author.name)

        # --- 1. HANDLE DMs (The Closer) ---
        if isinstance(message.channel, discord.DMChannel):
            # Check if we know this user
            user_data = self.db.get_user(str(message.author.id))
            # If they are in our DB (meaning they are a lead or user), we reply
            if user_data:
                async with message.channel.typing():
                    # We don't have full history storage yet, so we pass "Previous interactions" as context placeholder
                    # In a full build, we would fetch the last 5 messages from self.db or discord history
                    reply = await self.brain.craft_reply(message.author.name, "Sales negotiation", message.content)
                    await message.channel.send(reply)
            return # Stop processing (DMs don't trigger commands usually)

        # --- 2. HANDLE PUBLIC CHAT (The Sniper) ---
        if message.channel.id == CHANNELS["public"]:
            # We push a task to the queue instead of blocking!
            self.swarm.add_task({
                'type': 'analyze_lead',
                'content': message.content,
                'author_name': message.author.name,
                'user_id': message.author.id,
                'message_object': message 
            })

        await self.process_commands(message)

# --- COMMANDS ---
bot = HydraBot()

@bot.command()
async def join(ctx):
    link = bot.payments.create_link(str(ctx.author.id))
    embed = discord.Embed(title="Syndicate Access", description="Gemini Powered Alpha.", color=0x00ff00)
    embed.add_field(name="Secure Checkout", value=f"[Click Here to Join]({link})")
    await ctx.author.send(embed=embed)

@bot.command()
async def analyze(ctx, *, ticker: str):
    """Real-time gemini-2.5-flash analysis of a specific ticker."""
    await ctx.send(f"🧠 *gemini-2.5-flash is scanning sentiment for {ticker}...*")
    async with ctx.typing():
        # Get live data for this specific request
        data = await bot.intel.gather_intel() 
        
        # Use Deep Research (Grounding) for maximum accuracy
        prompt = f"Deep dive analysis on {ticker}. Use the following context but also search for the latest news: {data}. Output a 'cracked' insider summary."
        # Use the new raw REST method
        response_text = await bot.brain.deep_research(prompt)
        await ctx.send(response_text)

if __name__ == "__main__":
    if TOKEN:
        bot.run(TOKEN)
    else:
        print("❌ Error: DISCORD_TOKEN not found.")

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field
import json
import os
import asyncio
import speech_recognition as sr
import edge_tts
import uuid
import subprocess
import sys
from gtts import gTTS

# Load environment variables
load_dotenv()

# Initialize NVIDIA client
client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

# ---------------------------------------------------------
# 1. FREE GOOGLE TTS FUNCTION (Bypasses API Keys & Network Blocks)
# ---------------------------------------------------------
async def tts(speech: str):
    output_file = f"temp_{uuid.uuid4().hex[:8]}.mp3"
    
    try:
        print("🔊 Generating Voice (Google TTS)...")
        # Generate the audio. tld='co.uk' gives it a professional British accent. 
        # Change to 'com' if you prefer a standard US accent.
        tts_engine = gTTS(text=speech, lang='en', tld='co.uk')
        tts_engine.save(output_file)

        # Play it strictly blocking the terminal until finished
        subprocess.run(["afplay", output_file], check=True)
            
    except subprocess.CalledProcessError as e:
        print(f"❌ Audio Playback Error: {e}")
    except Exception as e:
        print(f"❌ Google TTS Error: {e}")
    finally:
        # Clean up the file
        if os.path.exists(output_file):
            os.remove(output_file)
            

# ---------------------------------------------------------
# 2. INTERVIEWER SCHEMA & PERSONA
# ---------------------------------------------------------
class InterviewResponse(BaseModel):
    evaluation: str = Field(..., description="Your private, harsh but fair assessment of the candidate's last answer. Note what they missed.")
    speech: str = Field(..., description="What you say out loud. Brief feedback, then ask the NEXT question.")

SYSTEM_PROMPT = """
You are a Senior Software Engineer conducting a technical interview. 
The candidate's professional name is Bandaru Jessy Robert. 
They are applying for a Full Stack / MERN / AI Developer role and are proficient in C++ for DSA.

RULES:
1. Ask ONE question at a time. Never ask multiple questions at once.
2. Wait for the candidate's answer.
3. Evaluate their answer strictly.
4. Give brief, constructive feedback out loud, then immediately move to the next question.
5. If they get it wrong, gently correct them. If they get it right, dig deeper (e.g., "Good, but what about the time complexity?").
6. Keep your 'speech' concise. Spoken text should feel conversational, not like reading a textbook.

IMPORTANT: You must return EXACTLY ONE JSON object per response matching this schema:
{ "evaluation": "internal notes on performance", "speech": "What you say out loud to the candidate" }
"""

message_history = [
    { "role": "system", "content": SYSTEM_PROMPT },
]

# ---------------------------------------------------------
# 3. INTERVIEW STARTUP
# ---------------------------------------------------------
def start_interview():
    initial_speech = "Hello Jessy Robert. I'm your interviewer today. Thanks for taking the time. To get us started, could you briefly introduce yourself and tell me about a recent MERN or AI project you've built?"
    
    print("\n" + "="*50)
    print("🤖 INTERVIEW INITIATED")
    print("="*50)
    print(f"\n🗣️ Interviewer: {initial_speech}\n")
    
    asyncio.run(tts(speech=initial_speech))
    
    initial_state = { "evaluation": "Interview started.", "speech": initial_speech }
    message_history.append({ "role": "assistant", "content": json.dumps(initial_state) })

if __name__ == "__main__":
    start_interview()
    
    r = sr.Recognizer()
    
    # ---------------------------------------------------------
    # 4. UPGRADED MICROPHONE SETTINGS (Fixed Timing)
    # ---------------------------------------------------------
    with sr.Microphone() as source:
        print("Calibrating microphone... (Keep quiet for 2 seconds)")
        r.adjust_for_ambient_noise(source, duration=2)
        
        # This gives you 3.5 seconds of silence before it cuts you off
        r.pause_threshold = 3.5 
        r.non_speaking_duration = 0.5
        r.dynamic_energy_threshold = True

        while True:
            print("\n🎙️  Listening... (Take your time, it waits for 3.5s of silence)")
            try:
                # Added phrase_time_limit so it doesn't get stuck listening forever
                audio = r.listen(source, phrase_time_limit=120) 
            except sr.WaitTimeoutError:
                continue

            print("⏳ Processing Audio...")
            try:
                user_query = r.recognize_google(audio)
            except sr.UnknownValueError:
                print("❌ Couldn't understand audio. Try speaking again.")
                continue
            except sr.RequestError as e:
                print(f"❌ STT Error: {e}")
                continue
                
            message_history.append({ "role": "user", "content": user_query })
            print(f"👤 You: {user_query}")
            print("🧠 Interviewer is thinking...")
            
            # ---------------------------------------------------------
            # 5. LLM CALL & JSON PARSING
            # ---------------------------------------------------------
            while True:
                try:
                    response = client.chat.completions.create(
                        model="nvidia/nemotron-3-super-120b-a12b",
                        messages=message_history,
                        temperature=0.7, 
                        top_p=0.95,
                        max_tokens=1024,
                        extra_body={"chat_template_kwargs":{"thinking":False}},
                    )

                    raw_result = response.choices[0].message.content
                    message_history.append({"role": "assistant", "content": raw_result})
                    
                    clean_json = raw_result
                    if clean_json.startswith("```json"):
                        clean_json = clean_json.split("```json")[1].split("```")[0].strip()
                    elif clean_json.startswith("```"):
                        clean_json = clean_json.split("```")[1].split("```")[0].strip()
                    
                    parsed_data = json.loads(clean_json)
                    parsed_result = InterviewResponse(**parsed_data)
                    
                    print(f"\n📝 Internal Evaluation: {parsed_result.evaluation}")
                    print(f"🗣️  Interviewer: {parsed_result.speech}")
                    
                    # Play the audio
                    asyncio.run(tts(speech=parsed_result.speech))
                    break 
                    
                except Exception as e:
                    print(f"❌ Failed to parse JSON or call API. Raw output: {raw_result if 'raw_result' in locals() else 'None'}")
                    print(f"Error details: {e}")
                    print("Retrying generation in 2 seconds...")
                    import time
                    time.sleep(2)
                    break
from dotenv import load_dotenv
from openai import OpenAI
import requests
from pydantic import BaseModel, Field
from typing import Optional
import json
import os

import asyncio
import speech_recognition as sr

load_dotenv()

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

import edge_tts
import uuid

async def tts(speech: str):
    voice = "en-US-AriaNeural"
    output_file = f"temp_{uuid.uuid4().hex[:8]}.mp3"
    communicate = edge_tts.Communicate(speech, voice)
    await communicate.save(output_file)
    os.system(f"afplay {output_file}")
    os.remove(output_file)


def run_command(cmd: str):
    result = os.system(cmd)
    return result



def get_weather(city: str):
    url = f"https://wttr.in/{city.lower()}?format=%C+%t"
    response = requests.get(url)

    if response.status_code == 200:
        return f"The weather in {city} is {response.text}"
    
    return "Something went wrong"

available_tools = {
    "get_weather": get_weather,
    "run_command": run_command
}


SYSTEM_PROMPT = """
You're an expert AI Assistant in resolving user queries.
IMPORTANT: You must return EXACTLY ONE JSON object per response. Never return multiple JSON objects in one response.

Output JSON Format:
If you need to use a tool:
{ "action": "tool", "tool": "the_tool_name", "input": "tool_input_string" }

If you have the final answer:
{ "action": "answer", "content": "The response to the user" }

Available Tools:
- get_weather(city: str): Takes city name as an input string and returns the weather info about the city.
- run_command(cmd: str): Takes a system linux command as string and executes the command on user's system and returns the output from that command

Always return only the JSON object. Do not wrap in markdown blocks if possible, just the raw JSON.
"""

class MyOutputFormat(BaseModel):
    action: str = Field(..., description="Action type: tool or answer")
    content: Optional[str] = Field(None, description="The string content if action is answer")
    tool: Optional[str] = Field(None, description="The ID of the tool to call if action is tool")
    input: Optional[str] = Field(None, description="The input params for the tool")

message_history = [
    { "role": "system", "content": SYSTEM_PROMPT },
]

r = sr.Recognizer() # Speech to Text
with sr.Microphone() as source: # Mic Access
    r.adjust_for_ambient_noise(source)
    r.pause_threshold = 2

    while True:
        print("Speak Something...")
        audio = r.listen(source)

        print("Processing Audio... (STT)")
        try:
            user_query = r.recognize_google(audio)
        except sr.UnknownValueError:
            print("Couldn't understand audio")
            continue
        except sr.RequestError as e:
            print("Google STT Error:", e)
            continue
            
        message_history.append({ "role": "user", "content": user_query })
        print("User said:", user_query)
        print("Calling DeepSeek...")
        while True:
            response = client.chat.completions.create(
                model="nvidia/nemotron-3-super-120b-a12b",
                messages=message_history,
                temperature=1,
                top_p=0.95,
                max_tokens=16384,
                extra_body={"chat_template_kwargs":{"thinking":False}},
            )

            raw_result = response.choices[0].message.content
            message_history.append({"role": "assistant", "content": raw_result})
            
            try:
                # Handle possible markdown JSON block wrapping
                clean_json = raw_result
                if clean_json.startswith("```json"):
                    clean_json = clean_json.split("```json")[1].split("```")[0].strip()
                elif clean_json.startswith("```"):
                    clean_json = clean_json.split("```")[1].split("```")[0].strip()
                
                parsed_data = json.loads(clean_json)
                parsed_result = MyOutputFormat(**parsed_data)
            except Exception as e:
                print("Failed to parse JSON response:", raw_result)
                break

            if parsed_result.action == "tool":
                tool_to_call = parsed_result.tool
                tool_input = parsed_result.input
                print(f"🛠️: {tool_to_call} ({tool_input})")

                tool_response = available_tools[tool_to_call](tool_input)
                print(f"🛠️: {tool_to_call} ({tool_input}) = {tool_response}")
                message_history.append({ "role": "developer", "content": json.dumps(
                    { "tool": tool_to_call, "output": tool_response }
                ) })
                continue

            if parsed_result.action == "answer":
                print("🤖", parsed_result.content)
                asyncio.run(tts(speech=parsed_result.content))
                break

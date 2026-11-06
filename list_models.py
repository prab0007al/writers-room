import os, json, urllib.request
from dotenv import load_dotenv

load_dotenv()
url = ("https://generativelanguage.googleapis.com/v1beta/models"
       f"?key={os.environ['GEMINI_API_KEY']}&pageSize=200")
with urllib.request.urlopen(url) as r:
    data = json.load(r)
for m in data["models"]:
    if "generateContent" in m.get("supportedGenerationMethods", []):
        print(m["name"].removeprefix("models/"))
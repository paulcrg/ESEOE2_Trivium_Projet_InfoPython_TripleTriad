import os
import json
from groq import Groq

class DraughtsBot:
    def __init__(self):
        
        key = os.environ.get("GROQ_API_KEY")
        
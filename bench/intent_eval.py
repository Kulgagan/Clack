"""Does Clack do it or talk about it? Every phrase through the real decision (intent.route), with the talk model deciding the
unclear ones. Phrases marked "log" were said to Clack for real and got an explanation instead of the action.

Usage:
  uv run --project brain python bench/intent_eval.py
"""

from __future__ import annotations

import asyncio
import statistics
import time

from clack_brain import intent
from clack_brain.llm.engine import ChatMessage
from clack_brain.llm.factory import make_engine
from clack_brain.llm.profiles import load_models_config

DO = [  # said for real (log), then others
    "No, I want you to go to YouTube and search up how LLMs actually work.",
    "No, Clack, I mean like go to Chrome and then search up YouTube there so I can watch a video about how LLMs work.",
    "Clack go open Google Chrome.", "Clack go to Google Chrome and search up ha search up YouTube.",
    "Hey Clack, open up Google Chrome and on a new tab search up YouTube.", "Search up how LLMs actually work. I want to know more about LLMs.",
    "Cleck, we're in Google Chrome right now. I want you to open a tab for Krillian.", "clack search up krillion.io",
    "Clock, search up krillion dot io", "Quack search up krillion.io for me", "Okay so I'm on YouTube, search up krillion.io",
    "I want to watch a video about black holes", "I need the calculator", "We need to get to my downloads folder", "a new tab please", "next video",
    "this is too loud", "it's too bright in here, dim the screen", "make it full screen", "put on some lofi", "I'd rather have dark mode on",
    "can you get me to my email", "take me to reddit", "let me see my downloads", "volume down", "Spotify please", "I want this window gone",
    "you should open the settings", "Clack the wifi, turn it off", "yeah go ahead and click that", "try the second one instead", "get rid of this popup",
    "Can you find me a flight to Rome on Google", "bigger text please", "start a timer for ten minutes", "just do it", "go back to the last page",
]
TALK = [
    "Yo Clack, how's it going?", "what is this?", "How do I turn on dark mode?", "explain this diagram", "can you explain how this works",
    "I don't understand this part", "I'm confused about the second step", "tell me about black holes", "why is my wifi slow", "is this a good price?",
    "that's cool", "thanks Clack", "what does this button do", "walk me through this", "how would I search for something on YouTube?",
    "give me a summary of this page", "I wonder what this error means", "so this is a neural network right?", "which one should I pick",
    "help me understand this code", "where is the export button?", "show me how to open a new tab", "I think this is wrong, what do you think",
    "write a reply saying I can make Thursday", "what did you just do", "good job", "my name is Kul", "remember that I like short answers",
    "what's the difference between these two", "Clack, can you see my screen?", "draw me a diagram of how it works", "I'm learning about LLMs, how do they work?",
]


async def main():
    cfg = load_models_config()
    eng = make_engine(cfg.models[cfg.profiles["balanced"]["talk"]])
    await eng.load()
    await eng.prewarm(ChatMessage("system", intent.ROUTE_PROMPT))  # as server.Brain does after loading
    bad, times = [], []
    for want, qs in (("do", DO), ("talk", TALK)):
        for q in qs:
            sure = intent.quick_route(q)
            t0 = time.monotonic()
            got = await intent.route(q, eng)
            if not sure:
                times.append(time.monotonic() - t0)
            if got != want:
                bad.append(f"  {want.upper()} -> {got}  ({'rules' if sure else 'model'})  {q}")
    n = len(DO) + len(TALK)
    print(f"right: {n - len(bad)}/{n}; asked the model {len(times)} times, median {statistics.median(times) * 1000:.0f} ms, slowest {max(times) * 1000:.0f} ms")
    print("\n".join(bad))


if __name__ == "__main__":
    asyncio.run(main())

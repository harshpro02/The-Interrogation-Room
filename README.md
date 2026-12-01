# The Interrogation Room

A small detective game built for Case Closed 2026 (Hacktoberfest Hack Day), based on the NorthPoint "Million Dollar Mystery" case.

## How to play

NorthPoint spent $22M on new technology and lost $400M in client assets. Four insiders tell four different stories.

1. Pick one of the four: the COO, the CTO, the Head of Advisor Operations, or the anonymous advisor.
2. Question them. Each one answers in character and only knows the facts of the case.
3. When you think you know whose story the evidence supports, write your verdict and submit it. The chief stamps it CASE CLOSED, CLOSE BUT INCOMPLETE, or CASE STILL OPEN, and tells you what you missed.

## How to run it

Play it at https://harshpro02.github.io/The-Interrogation-Room/. No key or install is needed.

To run it yourself, open `index.html` in a browser and paste a free key from Google AI Studio at the top. A pasted key is sent only to Google and is never saved.

## Keyless play

Without a key, the page sends questions to a small relay (`relay/relay.py`) that holds one server-side Gemini key. It runs beside my other portfolio demos on a single AWS EC2 host, behind Caddy for HTTPS. So the relay cannot become a free general-purpose model proxy, it:

* accepts requests only from this page's origin
* forwards only the two Gemma models and text-only conversations of bounded length
* caps every answer at 400 tokens
* allows each visitor 30 requests per 10 minutes and everyone together 1,500 per day
* logs no prompts, answers or IP addresses

Run its tests with `python -m unittest discover -s relay`.

## Built with

* Gemma 4 (`gemma-4-26b-a4b-it`), an open weight model, called through the Gemini API
* Plain HTML, CSS and JavaScript in a single file
* A dependency-free Python relay in Docker for keyless play

## Notes

All characters and figures are fictional and come from the case study provided at the event. Model answers may contain mistakes.

## License

MIT

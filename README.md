# The Interrogation Room

A small detective game built for Case Closed 2026 (Hacktoberfest Hack Day), based on the NorthPoint "Million Dollar Mystery" case.

## How to play

NorthPoint spent $22M on new technology and lost $400M in client assets. Four insiders tell four different stories.

1. Pick one of the four: the COO, the CTO, the Head of Advisor Operations, or the anonymous advisor.
2. Question them. Each one answers in character and only knows the facts of the case.
3. When you think you know whose story the evidence supports, write your verdict and submit it. The chief stamps it CASE CLOSED, CLOSE BUT INCOMPLETE, or CASE STILL OPEN, and tells you what you missed.

## How to run it

1. Create a free API key in Google AI Studio.
2. Open `index.html` in a browser.
3. Paste the key at the top and start questioning.

No install or build step is needed. The key is used only for requests from the page and is never saved.

## Built with

* Gemma 4 (`gemma-4-26b-a4b-it`), an open weight model, called through the Gemini API
* Plain HTML, CSS and JavaScript in a single file

## Notes

All characters and figures are fictional and come from the case study provided at the event. Model answers may contain mistakes.

## License

MIT

# fun

Separate small projects, one per folder. There is no shared code and no build step.

| Path | What it is | Main files | Try or test it |
|---|---|---|---|
| `index.html` | Ultimate Tic-Tac-Toe, one page | itself | open it in a browser |
| `minecraft` | Minecraft-style game in Turkish. It is HTML without a file ending | itself | copy it to a `.html` file and open it |
| `military-news/` | 3D globe of world news | `app.js` (logic), `countries.js` (country data), `style.css` | `python3 -m http.server` in the folder |
| `tech-news/` | 3D globe of tech news, based on `military-news/` | same, plus `topics.js` (fields and search words) | same |
| `wifi_radar/` | Python and pygame Wi-Fi map | `wifi_radar/scanners.py` (Wi-Fi per system), `tracker.py`, `ui.py` | `cd wifi_radar && python -m pytest tests`; demo: `python -m wifi_radar --sim` |
| `audio-ears/` | MCP server that lets Claude hear audio | `server/index.js` | `cd audio-ears && npm test` |
| `worksheet-answers/` | Skill that writes answers onto PDFs | `scripts/worksheet.py` | `python3 -m unittest discover -s worksheet-answers/evals` |

## Working here

- Work only in the folder the task is about. For a new project, make a new folder and add a row above.
- Never open `vendor/` folders. They hold about 7 MB of libraries and map data.
- The app files are long. Search for the function and read that part, not the whole file.
- The GitHub check only prints a message, so a green check does not prove the code works. Run the tests above.
- The news pages fetch live data, so they can look empty where the network is blocked.
- After changing `audio-ears/`, rebuild `audio-ears.mcpb`, because people install that file.

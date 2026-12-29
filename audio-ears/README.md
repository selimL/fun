# Audio Ears

An add-on that lets Claude hear audio files instead of working from a transcript.

Claude cannot take in sound: its API accepts text, images and documents only. Audio Ears gives it a `listen_to_audio` tool. Claude sends the original recording and a question to Google's Gemini, which hears audio directly, and answers you from what was heard. Claude can ask again to check a detail or focus on one moment.

You can ask things like:

- "Does she sound annoyed in `~/Downloads/voice-note.m4a`?"
- "Listen to my French in `/Users/me/french.mp3`. Which words do I pronounce badly?"
- "What instruments are in this song, and where does the mood change?"
- "Compare these two takes. Which one is recorded better?"

## Set up

Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) first.

**Claude Desktop:** download [`audio-ears.mcpb`](audio-ears.mcpb), open it, choose Install and paste the key.

**Claude Code** (needs Node.js 20 or later):

```bash
claude plugin marketplace add selimL/fun
```

```bash
claude plugin install audio-ears@selim-fun
```

Then run `/plugin configure audio-ears@selim-fun` in Claude Code to enter the key.

## Good to know

- **Give Claude the file's path.** The add-on runs on your computer and cannot open files attached to a chat. It does not work on claude.ai in a browser or in the phone app.
- **Your audio goes to Google**, under your own key and Google's terms and prices. Check them before you send private recordings. Recordings over 14 MB are uploaded first, and Google deletes them after 48 hours.
- **Claude hears through another model**, so it knows only what that model reports. It can mishear.
- Formats: mp3, wav, m4a, aac, ogg, oga, opus, flac, aif, aiff, webm. Limits: 10 files at a time, 2 GB per file, 9.5 hours in total.

## Develop

```bash
npm test
```

```bash
npm run build
```

`npm run build` makes `audio-ears.mcpb` again. The tests use a fake Gemini server and need no key.

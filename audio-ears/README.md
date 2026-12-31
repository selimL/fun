# Audio Ears

An add-on that lets Claude hear audio and watch videos, including YouTube, instead of working from a transcript.

Claude cannot take in sound or video: its API accepts text, images and documents only. Audio Ears gives it two tools, `listen_to_audio` and `watch_video`. Claude sends the original recording and a question to Google's Gemini, which hears and sees it directly, and answers you from what it reports. Claude can ask again to check a detail or focus on one moment.

You can ask things like:

- "Does she sound annoyed in `~/Downloads/voice-note.m4a`?"
- "Listen to my French in `/Users/me/french.mp3`. Which words do I pronounce badly?"
- "What instruments are in this song, and where does the mood change?"
- "Compare these two takes. Which one is recorded better?"
- "What does the teacher draw at 3:20 in this YouTube video?" (with the link)
- "Watch `~/Movies/presentation.mov`. How can I present better?"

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

- **Give Claude the file's path** or a YouTube link. The add-on runs on your computer and cannot open files attached to a chat. It does not work on claude.ai in a browser or in the phone app.
- **Your recordings go to Google**, under your own key and Google's terms and prices. Check them before you send private recordings. Recordings over 14 MB are uploaded first, and Google deletes them after 48 hours.
- **Claude hears through another model**, so it knows only what that model reports. It can mishear.
- **YouTube:** only public videos work, not private or unlisted ones. Google's free tier has a daily limit for YouTube videos.
- **Long videos use a lot of tokens.** Name the part you care about, such as "from 10:00 to 12:00", and only that part is analysed. The picture is sampled about once per second, so very fast action can be missed.
- Audio formats: mp3, wav, m4a, aac, ogg, oga, opus, flac, aif, aiff, webm. Up to 10 files at a time and 9.5 hours in total.
- Video formats: mp4, m4v, mov, webm, avi, mpg, mpeg, wmv, flv, 3gp. One video at a time.
- Each file can be up to 2 GB.

## Develop

```bash
npm test
```

```bash
npm run build
```

`npm run build` makes `audio-ears.mcpb` again. The tests use a fake Gemini server and need no key.

# Agartha Emotes

Emotes that several players do together, for servers with [Emotecraft](https://modrinth.com/mod/emotecraft).

- **Group dances:** right-click someone who is dancing to join them in time. Any Emotecraft emote works.
- **Partner emotes:** ask someone for a high five, a handshake or a salsa. When they accept, both players are placed face to face and start together.
- **Dances from recorded movement:** the emotes in `emotes/` come from motion capture.

## Your own emotes

`tools/motion.py` turns recorded movement into an Emotecraft emote. It needs Python 3 and NumPy.

```
python3 tools/motion.py clips.json recordings emotes
python3 tools/preview.py moonwalk.png 16 emotes/agartha_moonwalk.json
```

| Recording | Files |
| --- | --- |
| Video of yourself, through an app that exports BVH | `.bvh` |
| ActorX | `.psa` |
| UEFormat, version 10 or newer | `.ueanim`, with the `.uemodel` of its character in the same folder |

Each entry of `clips.json` is one emote:

- `files`: the recording. Two files, one for each person, make a partner emote.
- `from`, `to`: the part to use, in seconds.
- `loop`: `[4, 9]` looks for 4 to 9 seconds that repeat well, `true` repeats the whole recording. Without it, the emote plays once.

For every emote, the program prints how far its arms and legs point away from the recording. The folders `recordings/` and `private/` are not part of the repository, so files that may not be shared can stay there.

## Credits

The data used in this project was obtained from [mocap.cs.cmu.edu](http://mocap.cs.cmu.edu). The database was created with funding from NSF EIA-0196217. The BVH conversion is by Bruce Hahne.

The code is under the [MIT license](LICENSE).

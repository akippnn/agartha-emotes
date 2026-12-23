# Agartha Emotes

Emotes that several players do together, for servers with [Emotecraft](https://modrinth.com/mod/emotecraft).

- **Group dances:** right-click someone who is dancing to join them in time. Any Emotecraft emote works.
- **Partner emotes:** ask someone for a high five, a handshake or a salsa. When they accept, both players are placed face to face and start together.
- **Dances from recorded movement:** the emotes in `emotes/` come from motion capture.

## Your own recordings

`tools/motion.py` turns a BVH recording into an Emotecraft emote. It needs Python 3 and NumPy.

```
python3 tools/motion.py clips.json recordings emotes
python3 tools/preview.py moonwalk.png 16 emotes/agartha_moonwalk.json
```

Each entry of `clips.json` names an emote and its recording. `loop` is the shortest and longest length in seconds of a dance that repeats, and two files make a partner emote. The folders `recordings/` and `private/` are not part of the repository.

## Credits

The data used in this project was obtained from [mocap.cs.cmu.edu](http://mocap.cs.cmu.edu). The database was created with funding from NSF EIA-0196217. The BVH conversion is by Bruce Hahne.

The code is under the [MIT license](LICENSE).

<!-- Made by BUSY Bar Emulator from catalog.json. Edit it freely: once you change it, it is yours and is not made again. -->

# Lowkey

Pelvic floor (Kegel) exercises, paced quietly on your desk. A glowing orb rises and holds while the bar says HOLD, lets go for REST, and a row of bars goes dark second by second, so you never count. The display only ever says HOLD, REST and QUICK.

<img src="screenshots/front-1@8x.png" width="576" alt="Lowkey on a BUSY Bar: HOLD, a bar goes dark each second">
<img src="screenshots/front-2@8x.png" width="576" alt="Lowkey on a BUSY Bar: REST">
<img src="screenshots/front-3@8x.png" width="576" alt="Lowkey on a BUSY Bar: QUICK lifts">
<img src="screenshots/front-4@8x.png" width="576" alt="Lowkey on a BUSY Bar: done, 1 of 3 today">
<img src="screenshots/front-5@8x.png" width="576" alt="Lowkey on a BUSY Bar: ready, level 4">
<img src="screenshots/back-1@4x.png" width="480" alt="Lowkey on a BUSY Bar, the back display: lift and hold, rep 3 of 10">
<img src="screenshots/back-2@4x.png" width="480" alt="Lowkey on a BUSY Bar, the back display: let go fully, rep 4 of 10">
<img src="screenshots/back-3@4x.png" width="480" alt="Lowkey on a BUSY Bar, the back display: quick lift 2 of 10">
<img src="screenshots/back-4@4x.png" width="480" alt="Lowkey on a BUSY Bar, the back display: nice one">
<img src="screenshots/back-5@4x.png" width="480" alt="Lowkey on a BUSY Bar, the back display: level 4: 10 x 10 s, the next nudge">

## How to use

- **Start**: Starts a round, pauses it and goes on
- **Wheel turn**: Chooses the level, 1 to 4
- **Wheel press**: The same as Start
- **Back**: Stops the round, or quits

How to find the right muscles, the levels, how often to train and the safety notes are on the info page: https://mortzart.github.io/lowkey/ (its source is docs/). A soft knock means lift, a tick means let go. Nudges come at three times a day (settings) until you've done three rounds. The back display shows your progress through the round, today's rounds and your streak. Lowkey is a timer, not medical advice. The orb's motion is drawn by tools/make_art.py and packed with the BUSY Bar firmware's seq2anim encoder; the sounds are made by tools/make_sounds.py.

## Settings

Change them in the BUSY Bar's local web interface.

- **Nudges**: Three gentle nudges a day, until you've done three rounds. Default: on.
- **First nudge**: Default: 10:00.
- **Second nudge**: Default: 13:30.
- **Third nudge**: Default: 16:30.
- **Pacing knocks**: A soft knock to lift, a lighter tick to let go. Default: on.
- **Tick every second**: Default: off.

## Build and install

```sh
npm ci
npm run build         # dist/dev.mortzart.lowkey.tgz
npm run app:install   # on a BUSY Bar connected over USB
```

Or open the folder in BUSY Bar Emulator and press Refresh.

## License

MIT: see [LICENSE](LICENSE).

Made for [BUSY Bar](https://busy.app).

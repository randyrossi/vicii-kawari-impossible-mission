# im-kawari.patch

Turns the version of Impossible Mission found at https://csdb.dk/release/?id=40113
into a Kawari enhanced version.  The patch holds only the differences: approx 16kb,
not the original game.

![Screenshot of Impossible Mission on the Commodore 64](images/im-kawari.png)

# What changes?

Hires sprites have more colors (main character has hair, shirt, pants, shoes).
Robots are hires sprites now.
Background is textured with lighting and shadow effects.
Pocket computer replaced by cell phone with battery indicator.

NOTE: Kawari firmware 1.20 or higher is required to run this software.

| file | SHA-256 |
|---|---|
| input: `i.mission+5Z_rem` (38,698 bytes) | `dfaceccf60768f61b7ac54e268d401e5a57515138f6a6b8832649cc45fbd1c85` |

You will need VICE's c1541 tool installed.

## Extract the prg from Impossible Mission+5DFH disk (1997)

    c1541 -attach 'Impossible Mission.d64' -read 'i.mission+5Z/rem'

NOTE: This saves a file named 'i.mission+5Z_rem'

## Apply the patch

Needs Python 3.6 or later, no extra packages.

    python3 apply_patch.py i.mission+5Z_rem im-kawari.patch . --d64 kawari-im.d64

You should see:

    wrote ./imk.prg: 26676 bytes, SHA-256 e546bcadbf9a45a14fe434b11aa520c140244768ac00d1c44bcff55bf31f135d
    wrote ./imk.main.prg: 51202 bytes, SHA-256 c1d62b614c5edfff24c1e235700670668faeb2737fe2abd203ba0de411e1734f
    wrote ./imk.d000.prg: 4098 bytes, SHA-256 5768943d0df9325f516ca5aa5f7cb07f061f90c180f539713559331540331852
    wrote ./imk.e000.prg: 8194 bytes, SHA-256 e0f8bf853e31dc78b314aba6ef2fca24acae77782a0b6417788dad35e9f54068
    wrote ./i.mission hi_

## kawari-im.d64 contains the patched game

NOTE: The game takes longer to load than the original.  Please be patient.  It is recommended to a fast loader cartridge if available.

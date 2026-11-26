GOAL:    a viewer remembers "a cursor buddy that types what I say and points at what it explains", and that it is free, local and private.
OUTPUT:  HyperFrames, 1920 x 1080, 30 fps, landscape. No voiceover; on-screen copy only.
TIME:    35.85 s x 30 = 1076 frames. No music bed (no source without a HeyGen sign-in); SFX + the logo sting.
LOOK:    ground: brand paper #F4EFE6 + dot grid (rgba(110,106,100,.34) dots r 1.7 px on a 32 px grid, scales with the camera).
         ink #111111, ink-2 #3D3934, muted #6B655C (all from Brand.swift / home.html).
         accent: the buddy's colour only. Default Ember #FF5A36; the 7 tints (Ember, Amber #FFB020, Lime #8BD13A,
         Mint #22D3A6, Sky #2EA8FF, Iris #6E6BFF, Rose #FF4F9A) appear only on the buddy and on its drawn marks.
         display: New York (the app's serif voice) 500, 88-104 px, tracking -1%; UI text SF 500/600; hand labels Caveat.
         medium: macOS windows on paper (white, r 22, shadow 0 30 80 / .14) and Liquid Glass (frost 14 px, white
         tint .62 -> .30, 1 px specular top rim, .12 drop shadow) used only where the app uses it: dictation bubble,
         caption, keycaps.
OBJECTS: the user's cursor (black macOS arrow, white rim, 64 px tall in wide shots);
         the buddy (Clack's kite arrow from BuddyCursorView: points 0,0 18,7 9,9 7,18, x3, white 1.5 rim, glow,
         thinking dots, speaking waves, release sparks);
         glass keycaps fn ⌃ (dictate) and ⌃ ⌥ (talk), the real default chords;
         a Notes-style window; a water-cycle diagram in a viewer window; code, chart, map, mail and notes windows;
         the logo cut from assets/Logo with wordmark@2x.png (cursor + halo, wordmark), never redrawn.
MOTION:  arrivals expo.out / power3.out; camera power2.inOut 0.7-0.9 s; whip exits power3.in 0.4 s with 14 px blur;
         buddy flights are quadratic arcs, 0.35-0.7 s by distance, power2.inOut (as BuddyPanel.swift);
         titles: per-word blur 8 -> 0 in 0.16 s, 0.06-0.08 s apart, then dead still; exits blur-out 0.2 s.
SHOTS:   0.0-4.2   hook: cursor + buddy sweep in already moving; "Your cursor / just got a buddy"; the buddy loops
                   the cursor cycling all 7 colours, underlines "buddy" in rough Ember; whip right.
         4.2-11.9  dictate: "Talk, and it types for you", glass fn ⌃ press; click a note's empty line; push in 1.55x;
                   glass bubble "Listening..." then raw words with fillers; release = wiggle + sparks, "Transcribing...",
                   clean sentence types in; whip up.
         11.9-29.25 point: "Ask, and it shows you", ⌃ ⌥; question bubble; thinking dots; glass caption pages while the
                   buddy flies sea -> cloud -> rain -> river, circling/arrowing/tracing in Ember with the camera
                   following; pull back to the annotated diagram; pull back again to 6 windows: the buddy hops
                   code / chart / map / mail / notes changing colour per app, "Anywhere on your screen"; windows blur
                   away; buddy turns ink and leaves left.
         29.25-35.85 end card: wordmark blurs in alone; the haloed logo cursor flies in and clacks it into the lockup
                   (logo sting peak on the bump); "completely free, local, and private" 40 px; "coming to macOS"
                   28 px; hold 2.3 s; everything blurs out while the paper goes to black; 0.7 s of black.
BANNED:  thinking dots outliving the thinking state (fixed after the first snapshot); dark void ground; glow orbs, particles as decoration (sparks only on key release, as the app does); purple/blue
         gradients; italic accent words, numbered labels, monospace caps labels, pill chips; everything fading and
         sliding up; titles moving after they land; corner labels/HUD; three cards in a row; docked logo; glass used
         anywhere the app does not use glass.
QA:      t=0.0 (thumbnail not empty), 1.8 (all-colour loop), 3.35 (underline under "buddy"), 8.4 (bubble words readable),
         10.3 (clean sentence in the note), 13.9 (question bubble), 17.0 (circle on evaporation + caption), 19.0
         (cloud circle), 24.5 (whole annotated diagram), 26.6 (6 windows, coloured marks, title), 33.0 (lockup + copy),
         35.5 (black).

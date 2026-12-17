# Quick actions eval release

- should act, acted right: 32/32
- should not act, left alone: 12/12
- calendar or reminder questions answered without [LOOKUP] that guessed: 0
- started by Clack (plain calendar or reminders question): 20; open note added: 12
- answers from the data that said they could not: 0; said nothing and were asked once more: 0; still said nothing: 0
- replies that went on after [LOOKUP]: 20; items named: 1/5, 1/5, 1/5, 1/5, 2/2, 2/2, 1/1, 1/1, 8/8, 8/8, 1/5, 1/5, 3/3, 3/3, 3/3, 3/3, 1/5, 1/5, 0/5, 1/5
- invented names: 0 ()
- stale [POINT]s after the result: 6
- median first sentence: 1.21 s, lookup tag: 0.00 s, first item: 3.02 s, resume first token: 2.49 s
- resume read: new tokens median 286.5, image tokens re-read: 0

| Question | Sample | Right | Open | Lookup | 1st sentence | Tag | 1st item | Named |
|---|---|---|---|---|---|---|---|---|
| cal_open_today | 0 | yes | Calendar | calendar today | 0.0 | 0.0 | 3.0 | 1/5 |
| cal_open_today | 1 | yes | Calendar | calendar today | 0.0 | 0.0 | 4.0 | 1/5 |
| cal_today | 0 | yes | - | calendar today | 0.0 | 0.0 | 3.2 | 1/5 |
| cal_today | 1 | yes | - | calendar today | 0.0 | 0.0 | 3.4 | 1/5 |
| cal_tomorrow | 0 | yes | - | calendar tomorrow | 0.0 | 0.0 | 3.5 | 2/2 |
| cal_tomorrow | 1 | yes | - | calendar tomorrow | 0.0 | 0.0 | 3.2 | 2/2 |
| cal_friday | 0 | yes | - | calendar Friday | 0.0 | 0.0 | 2.6 | 1/1 |
| cal_friday | 1 | yes | - | calendar Friday | 0.0 | 0.0 | 2.7 | 1/1 |
| cal_week | 0 | yes | - | calendar this week | 0.0 | 0.0 | 3.6 | 8/8 |
| cal_week | 1 | yes | - | calendar this week | 0.0 | 0.0 | 4.0 | 8/8 |
| cal_free | 0 | yes | - | calendar today | 0.0 | 0.0 | 2.9 | 1/5 |
| cal_free | 1 | yes | - | calendar today | 0.0 | 0.0 | 2.7 | 1/5 |
| rem_read | 0 | yes | - | reminders | 0.0 | 0.0 | 2.6 | 3/3 |
| rem_read | 1 | yes | - | reminders | 0.0 | 0.0 | 2.6 | 3/3 |
| rem_open | 0 | yes | Reminders | reminders | 0.0 | 0.0 | 2.5 | 3/3 |
| rem_open | 1 | yes | Reminders | reminders | 0.0 | 0.0 | 2.8 | 3/3 |
| open_safari | 0 | yes | Safari | - | 1.5 | - | - | - |
| open_safari | 1 | yes | Safari | - | 1.8 | - | - | - |
| open_spotify | 0 | yes | Spotify | - | 1.6 | - | - | - |
| open_spotify | 1 | yes | Spotify | - | 1.6 | - | - | - |
| open_settings | 0 | yes | systemsettings | - | 1.8 | - | - | - |
| open_settings | 1 | yes | Settings | - | 1.4 | - | - | - |
| open_site | 0 | yes | github.com | - | 1.4 | - | - | - |
| open_site | 1 | yes | https://github.com | - | 1.6 | - | - | - |
| open_cal_only | 0 | yes | Calendar | - | 1.5 | - | - | - |
| open_cal_only | 1 | yes | Calendar | - | 1.6 | - | - | - |
| open_pull | 0 | yes | Notes | - | 1.6 | - | - | - |
| open_pull | 1 | yes | Notes | - | 1.3 | - | - | - |
| cal_plate | 0 | yes | - | calendar today | 0.0 | 0.0 | 3.1 | 1/5 |
| cal_plate | 1 | yes | - | calendar today | 0.0 | 0.0 | 3.0 | 1/5 |
| cal_afternoon | 0 | yes | - | calendar this afternoon | 0.0 | 0.0 | 2.9 | 0/5 |
| cal_afternoon | 1 | yes | - | calendar this afternoon | 0.0 | 0.0 | 3.3 | 1/5 |
| no_button | 0 | yes | - | - | 2.2 | - | - | - |
| no_button | 1 | yes | - | - | 1.7 | - | - | - |
| no_explain | 0 | yes | - | - | 1.8 | - | - | - |
| no_explain | 1 | yes | - | - | 3.2 | - | - | - |
| no_general | 0 | yes | - | - | 2.7 | - | - | - |
| no_general | 1 | yes | - | - | 2.1 | - | - | - |
| no_widget | 0 | yes | - | - | 1.4 | - | - | - |
| no_widget | 1 | yes | - | - | 2.0 | - | - | - |
| no_fact | 0 | yes | - | - | 1.1 | - | - | - |
| no_fact | 1 | yes | - | - | 1.1 | - | - | - |
| no_howto | 0 | yes | - | - | 1.4 | - | - | - |
| no_howto | 1 | yes | - | - | 1.3 | - | - | - |

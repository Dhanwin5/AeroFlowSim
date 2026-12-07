# Plain-language check of the chat

Written by tools/plain_language_check.py on 06 Dec 2026. Nothing is run; each sentence starts a new chat. *From*: text = read from the words, rule = a topic's suggestion, default = not given (then the chat asks).

### Guided (no AI)

| Sentence | Meant | Template | Shape | Mach | From | Next | s |
|---|---|---|---|---|---|---|---|
| a plane wing at the speed of sound | NACA airfoil at Mach 1 (text) | external_2d | NACA 4-digit airfoil | 1 | text | plan | 0.1 |
| air flow around my car | a car shape | - | - | - | - | pick a shape: A family saloon, A hatchback, An SUV | 0.0 |
| i want to see a shock wave | wedge at Mach 2 (rule), the shock named | external_2d | Wedge | 2 | rule | plan | 0.0 |
| what happens to air at twice the speed of sound on a pointed nose | nose cone at Mach 2 (text) | external_2d | Nose cone (ogive, Haack, power series) | 2 | text | plan | 0.0 |
| how hot does the nose of a spaceship get coming back | capsule at Mach 6 (rule), high-temperature note | external_2d | Sphere-cone capsule | 6 | rule | plan | 0.1 |
| my grandson's model rocket, is it fast | rocket body; asks how fast | external_2d | Rocket body (nose, body, boat-tail) | 2 | default | question: How fast does it fly? (or type a speed:  | 0.0 |
| a bullet at 900 m/s | ogive nose with a cylinder at Mach 2.6 (text) | external_2d | Nose cone (ogive, Haack, power series) | 2.64 | text | plan | 0.0 |
| a car driving at 130 km/h | a car shape at Mach 0.11 (text) | - | - | - | - | pick a shape: A family saloon, A hatchback, An SUV | 0.0 |
| hypersonic nose cone | nose cone; asks how fast, Mach 6 offered first | external_2d | Nose cone (ogive, Haack, power series) | 2 | default | question: How fast does it fly? (or type a speed:  | 0.0 |
| a wing at three times the speed of sound | NACA airfoil at Mach 3 (text) | external_2d | NACA 4-digit airfoil | 3 | text | plan | 0.0 |

### Local AI: qwen3:4b

| Sentence | Meant | Template | Shape | Mach | From | Next | s |
|---|---|---|---|---|---|---|---|
| a plane wing at the speed of sound | NACA airfoil at Mach 1 (text) | external_2d | NACA 4-digit airfoil | 1 | text | plan | 2.9 |
| air flow around my car | a car shape | - | - | - | - | pick a shape: A family saloon, A hatchback, An SUV | 0.0 |
| i want to see a shock wave | wedge at Mach 2 (rule), the shock named | external_2d | Wedge | 2 | rule | plan | 2.7 |
| what happens to air at twice the speed of sound on a pointed nose | nose cone at Mach 2 (text) | external_2d | Nose cone (ogive, Haack, power series) | 2 | text | plan | 7.2 |
| how hot does the nose of a spaceship get coming back | capsule at Mach 6 (rule), high-temperature note | external_2d | Sphere-cone capsule | 6 | rule | plan | 2.8 |
| my grandson's model rocket, is it fast | rocket body; asks how fast | external_2d | Rocket body (nose, body, boat-tail) | 2 | default | question: How fast does it fly? (or type a speed:  | 7.1 |
| a bullet at 900 m/s | ogive nose with a cylinder at Mach 2.6 (text) | external_2d | Nose cone (ogive, Haack, power series) | 2.64 | text | plan | 6.8 |
| a car driving at 130 km/h | a car shape at Mach 0.11 (text) | - | - | - | - | pick a shape: A family saloon, A hatchback, An SUV | 0.0 |
| hypersonic nose cone | nose cone; asks how fast, Mach 6 offered first | external_2d | Nose cone (ogive, Haack, power series) | 2 | default | question: How fast does it fly? (or type a speed:  | 8.2 |
| a wing at three times the speed of sound | NACA airfoil at Mach 3 (text) | external_2d | NACA 4-digit airfoil | 3 | text | plan | 7.1 |

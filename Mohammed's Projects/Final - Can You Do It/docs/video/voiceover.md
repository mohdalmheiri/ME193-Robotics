# Voice-over script: "Inside my desk pet's language model"

A draft to rewrite in your own words before recording. One section per scene. **Animation**
is the current length of the scene preview; **spoken** is a rough estimate at a relaxed pace
(about 2.5 words per second). Record each scene as its own file; then each scene's pauses
get stretched to fit the recording, and the final render is at 1080p.

Facts in the script all come from the real model (see the docstring at the top of each scene
file for where each number comes from). If you reword, keep the numbers as they are, or check
with the data files in `docs/video/` first.

| # | Scene | File | Animation | Spoken (est.) |
|---|---|---|---|---|
| 0 | Robot footage (filmed) | - | 3-4 s | - |
| 1 | Intro | `scene1_intro.py` | 14.3 s | ~12 s |
| 2 | Predicting the next token | `scene2_next_token.py` | 15.7 s | ~22 s |
| 3 | Tokens and embeddings | `scene3_tokens.py` | 12.9 s | ~24 s |
| 4 | Attention | `scene4_attention.py` | 13.9 s | ~22 s |
| 5 | The MLP, and 24 layers | `scene5_mlp.py` | 13.7 s | ~22 s |
| 6 | Scores, then softmax | `scene6_softmax.py` | 15.7 s | ~17 s |
| 7 | The grammar crosses out impossible tokens | `scene7_grammar.py` | 16.0 s | ~30 s |
| 8 | How sure was it? | `scene8_confidence.py` | 14.9 s | ~30 s |
| 9 | Credits | `scene9_credits.py` | ~7.5 s | none |
| | **Total** | | **~2:09** | **~3:20 with this draft** |

With this draft the video would end up about 3:20 (still inside 2-4 min). Shorter wording
makes it shorter: the animation stretches to the voice, never the other way round.

---

## 0. Robot footage (3-4 s)
No voice-over (or start scene 1's line over it). Scene 1 begins with half a second of
background only, to cut from the footage.

## 1. Intro (0:04, animation 14.3 s)
On screen: the pet's LED face, then the message "drive forward two feet".

> This is my desk pet. I type plain English, like "drive forward two feet", and a small
> language model running on the robot itself turns it into a command it can do. Here's what
> happens inside that model in those few seconds.

## 2. Predicting the next token (animation 15.7 s)
On screen: the prompt (rules, 9 examples, the message: 381 tokens), the top-5 bars for each
step: drive 61.4%, then ":", "forward", a space, "2".

> A language model does one thing. It reads all the text so far (here, the pet's rules, nine
> examples and my message: 381 tokens) and gives a probability to every possible next token.
> "Drive" gets 61%. It picks the most likely one, adds it to the answer, and does it again: a
> colon, "forward", a space, "2". One token at a time.

## 3. Tokens and embeddings (animation 12.9 s)
On screen: the message cut into 4 tokens, each token's first embedding numbers, then the 2D
word map (20 words in 4 groups).

> First the text is cut into tokens, pieces of words from a list of 151,936. My message is four
> tokens: "drive", "forward", "two", "feet". Each token is then swapped for a list of 896
> numbers, its embedding. These numbers aren't random. For twenty words I checked, every word's
> closest neighbour was a word of the same kind: numbers near numbers, units near units. Here
> they are, squashed down to two dimensions.

## 4. Attention (animation 13.9 s)
On screen: the real attention grid of layer 9, head 8; the "feet" row; 94% to "two"; then all
336 heads.

> Attention lets each token pull in information from the others. Here's one real head from my
> model, the 8th head in layer 9: it makes every word look at the word right before it. "Feet"
> gives 94% of its attention to "two". That's just one of its 14 heads, in one of its 24 layers.
> Others do other jobs, and together they let the model work out what the words mean in context.

## 5. The MLP, and 24 layers (animation 13.7 s)
On screen: 896 numbers → a 70 × 70 grid of the 4,864 neurons (701 lit) → 896 numbers; then
Attention → MLP = one layer, × 24, 494,032,768 learned numbers.

> After attention, every token goes through a small neural network, an MLP. It widens the 896
> numbers to 4,864 neurons, then squeezes them back to 896. Here are the real values for "feet"
> in that same layer: only about one in seven responds strongly. Attention, then MLP: that's one
> layer. My model stacks 24 of them, with 494 million learned numbers in all.

## 6. Scores, then softmax (animation 15.7 s)
On screen: 151,936 scores (drive 21.8, text 20.5, ...), softmax, the chance bars, "score 1.3
higher → 3.7× the chance", answer: drive.

> After the last layer, the model takes the numbers at the very end and compares them with every
> token's row in that same table from the start: 151,936 scores. Softmax turns scores into
> chances that add up to 100%. A score just 1.3 higher means 3.7 times the chance. So "drive"
> gets 61%.

## 7. The grammar crosses out impossible tokens (animation 16.0 s)
On screen: answer so far "drive: forward 2"; the model wants ⟨end⟩ 80.3%; the grammar strikes
out ⟨end⟩, feet, fe, -foot, inch; " ft" 9.4% → 93.9%; 2 ft = 61 cm → capped at 50 cm.

> Here's where my pet differs from a chatbot. I asked the model directly. After "drive: forward
> 2", it wants to stop: 80% on "end". But a number needs a unit. The grammar, built from the
> pet's list of skills, allows only 19 of the 151,936 tokens here. "End", "feet", "inch" are
> crossed out. The chances left are shared out again, and "ft" goes from 9% to 94%. The answer is
> always a command the pet can run. Then Python turns two feet into 61 centimetres, and caps it
> at 50.

(Keep "I asked the model directly": in the real pet, the keyword rules answer this message
before the model is asked.)

## 8. How sure was it? (animation 14.9 s)
On screen: the meter (refuse below 0.2, ask 0.2-0.5, act above 0.5); on the UNO Q: "show
everyone you're worn out" 0.13 refused, "yo put a smiley up" 0.37 asked, "type HELLO" 0.80
acted; then our example: the 7 chances multiplied = 0.048.

> The pet also checks how sure the model was. It multiplies the chances of every token the model
> chose, before the grammar stepped in. Above 0.5, it acts: "type HELLO" scored 0.80. Between
> 0.2 and 0.5, it asks first: "yo put a smiley up", 0.37, "Want me to?". Below 0.2, it refuses.
> And our example? That 9% for "ft" pulls it down to 0.05. The grammar made the command valid,
> but the model wasn't sure, so the pet wouldn't act on it alone. In the real pet, the keyword
> rules catch this message first.

## 9. Credits (animation ~7.5 s)
On screen: lesson structure (3Blue1Brown, Deep Learning chapters 5-7), animation (Manim
Community), model (Qwen2.5-0.5B-Instruct), data, "Made by Mohammed", the pet's happy face.

> (optional) Thanks for watching.

# FilmKhoj

A movie streaming platform where you can find a film by its title, by a misspelt title, by an actor, or by describing what happens in it.

**[Open the live site](https://s-blip-hub.github.io/filmkhoj/web/)** and try "robot left alone cleaning earth" or "Godfahter".

![Search results for a film described by its story](docs/search.png)

## Where it comes from

In Open Soft 2023-24, IIT Kharagpur's inter-hall software event, the problem was a movie streaming platform with autocomplete, fuzzy search, semantic search, sign-in and paid plans. I took part as one of RP Hall's 21-member team. This repository is my own rebuild of that problem, made in December 2026. It is not the team's competition code.

## How well it finds films

5,744 films. Every number comes from [`scripts/evaluate.py`](scripts/evaluate.py) and is saved in [`eval/results.json`](eval/results.json).

| Test | Measure | Keyword search only | FilmKhoj |
|---|---|---|---|
| 400 titles with one or two random typos | Right film first | 33% | **99%** |
| 66 films described in plain words, no title | Right film first | 49% | **50%** |
| | Right film in the top 5 | 62% | **74%** |
| | Right film in the top 10 | 67% | **83%** |

Story search adds most in the top 5 and top 10. It barely changes how often the right film is first, because a plot description often fits several films. I wrote the descriptions myself: 100 in total, of which 34 were used to choose how much weight meaning gets against keywords, and the other 66 give the scores above.

A search takes about 30 ms on one CPU core, and autocomplete under 1 ms.

## How it works

```
typed text ─┬─ autocomplete   word-prefix index over titles and actors
            ├─ typo search    trigrams pick candidates, edit distance ranks them
            ├─ keywords       BM25 over title, cast, genre and plot
            └─ meaning        MiniLM sentence embeddings of the whole story and of each sentence
                              └── the last two are merged with reciprocal rank fusion
```

- **Only the story is embedded.** Descriptions are full of production notes ("directed by", "grossed"), so those sentences are dropped before embedding.
- **Two vectors work together.** One covers the whole story and one covers each sentence. The best single sentence finds the exact plot point someone remembers.
- **The live site has no server.** The same search is written in JavaScript and the 23 MB language model runs in the visitor's browser. A test checks that the browser and the Python service give the same answers.

## The service

`filmkhoj/api.py` is a FastAPI service with:

- accounts with scrypt-hashed passwords and signed tokens that expire
- watch later, favourites, history and star ratings
- three plans, with a payment flow copied from real gateways: create an order, verify an HMAC signature, activate the plan once, refund unused days. It runs in test mode, so no money moves
- playback links that expire after two hours, at the quality the plan allows
- admin routes to add, edit and delete films, which update every search index straight away
- a request limit per visitor

Five open movies from the Blender Foundation can be played. The other films are listed for search only.

## Run it

```bash
pip install -r requirements.txt
python scripts/get_model.py            # downloads the 23 MB language model
uvicorn filmkhoj.api:app               # http://localhost:8000 and /docs
python -m pytest -q                    # 39 tests
```

Or with Docker: `docker build -t filmkhoj . && docker run -p 8000:8000 filmkhoj`. Set `FILMKHOJ_ADMINS=you@example.com` before signing up to get an admin account.

## Limits

- The catalogue is American films from 1950 to 2023 with a long enough Wikipedia description, so many films are missing.
- The live site keeps lists in the visitor's own browser. Real accounts need the service.
- Sessions, limits and the database are built for one server.

## Credits

Film data: [wikipedia-movie-data](https://github.com/prust/wikipedia-movie-data), with descriptions from Wikipedia under CC BY-SA 4.0. Language model: [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), Apache 2.0. Films: Blender Foundation open movies through Wikimedia Commons. The code is under the MIT licence.

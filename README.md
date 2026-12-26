# Scifind

A physics formula database with a web app and a CLI tool.

## Quick Start

Click [here](https://scifind.onrender.com/quantities) to use the website.

If you want to host it yourself:

```bash
git clone https://github.com/Creeperman3000/Scifind.git
cd Scifind
pip install -r requirements.txt
python scifind_cli.py init                           # CLI
python api.py                                        # webapp
cd web && bun install && bun run dev -- --port 5173  # for development
```

## Project Structure

| Path               | Purpose                         |
| ------------------ | ------------------------------- |
| `scifind_cli.py`   | CLI entry point                 |
| `scifind_lib/`     | Library package                 |
| `api.py`           | Flask JSON API + SPA host       |
| `web/`             | SvelteKit (Svelte 5) SPA source |
| `schema.sql`       | Database schema                 |
| `seed.sql`         | Seed data                       |
| `locales/`         | Locale JSON files               |
| `wiki/`            | Documentation                   |
| `requirements.txt` | Dependencies                    |

See the [wiki](wiki/Home.md) to learn more.

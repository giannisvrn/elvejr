# Elvejr: rules for Claude

Read `SPEC.md` before starting work. It holds the plan, the architecture and the checklist.

## Always-on skills

- Humanizer for all prose people will read: README, write-up, LinkedIn posts, UI copy and the `SPEC.md` text. Code comments and commit messages are exempt.
- design-taste-frontend for every UI change in `app/`.
- ui-ux-pro-max (`/ui-ux-pro-max:ui-ux-pro-max`) every time we write or change UI, in `app/` or `mockups/`.

## Working rules

- Open data only, with the licence checked and the source credited wherever its data appears.
- Free tiers only. Never add a service that needs a payment card, or anything that costs money, without the user's OK.
- Secrets live only in GitHub Actions secrets, as tokens with the narrowest scope (the Hugging Face token writes only to the two dataset repos: public, and private for prices). Never commit secrets or `.env` files.
- A forecast is never shown without its backtest accuracy and a baseline next to it.
- Tick off items in the `SPEC.md` checklist as they're finished, and add new items there before starting work that isn't on it.
- Finish what you start. The user wants working code built for them, so don't turn tasks into exercises or tutorials.

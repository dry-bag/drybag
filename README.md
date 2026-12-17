# drybag skills

drybag keeps the private layers of your coding-agent setup (your rules, notes, hooks, skills and
allow rules) in an overlay repository of your own, and delivers them into your sessions with nothing
tracked in the project. Notes sync between your machines, and a new machine is restored from the
overlay. The project lives at [dry-bag/drybag](https://github.com/dry-bag/drybag).

This plugin holds four Agent Skills, each a short procedure around the `drybag` command:

- [`setup`](skills/setup/SKILL.md): configure a machine, offer the private overlay, and install
  the commit-message hook.
- [`attach`](skills/attach/SKILL.md): bind a repository to its overlay and point the agent's
  memory at its notes, or detach it.
- [`doctor`](skills/doctor/SKILL.md): diagnose an installation and relay each finding with its
  remedy.
- [`memory-sweep`](skills/memory-sweep/SKILL.md): inventory the notes, verify what they cite, and
  rewrite them to a rule plus a pointer.

## It needs the drybag CLI

The skills run `drybag` from your `PATH`. It needs Python 3.11 or newer, git, and macOS or Linux.
Install it with:

```sh
uv tool install drybag
```

## The full plugin

This skill-only plugin is what the Anthropic plugin directory lists. It does not carry drybag's
hooks, which deliver the overlay's standing rules and notes at the start of a session, give the
session hints and run the guards; `drybag doctor` reports when they are missing. The full Claude
Code plugin, with the hooks and the same skills, installs from the project's own marketplace:

```text
/plugin marketplace add dry-bag/drybag
/plugin install drybag@drybag
```

## Privacy

The skills are a set of instructions and hold no code, hooks or MCP servers. The `drybag` CLI makes
no network request of its own and sends no telemetry. It starts other programs only for the commands
that need them, as your user: `git fetch` and `git push` to your overlay's own remote when you
switch the note sync on, `gh` when you ask `setup` to create the overlay on GitHub, and
`claude plugin` for `setup --plugin`, `attach` and `detach`. The project's
[README](https://github.com/dry-bag/drybag#what-drybag-sends-where) lists each of them.

## License

[MIT](LICENSE)

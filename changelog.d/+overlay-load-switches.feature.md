A plate of the overlay (`common/`, a tag, a project) can hold `claude/load.json`, which says what Claude Code does not
load in the bound repository: `{"plugins": {"*": "off"}, "skills": {"*": "off"}, "rules": "off"}` leaves out the plugins
you enabled for every project, your own, bundled and claude.ai-synced skills, and `~/.claude/CLAUDE.md` with
`~/.claude/rules/`. `"on"` keeps one plugin or skill by name, and drybag's own plugin stays on. `drybag attach` merges the
settings into the main checkout's `.claude/settings.local.json` and leaves every entry you wrote there; `attach --check`
and `drybag doctor` name what is switched off, and `drybag detach` takes back only what `attach` added.

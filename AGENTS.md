# GremlinTexts

For a request to start or make a Short in this project, use the local
`gremlin-texts` workflow. If the user hasn't given a premise or asked for a
surprise, reply **only** with the following line and end the turn immediately.
Do no setup, brainstorming, file reads or tool calls first.

What’s your idea for this Short? One sentence is enough.

Treat the answer as the idea for that pending request. Once the user supplies
an idea (including "surprise me"), follow
`.agents/skills/gremlin-texts/SKILL.md` from production onward. Start directly
when the user already provided the idea. Keep the entire job private. Do not
publish, message anyone, schedule, commit production assets or use paid services
without authorization.

Engineering, documentation, testing and questions about this project are
ordinary development work. Do not launch a production run for those requests.
Keep all media and transcripts under the ignored `.private/` directory. Run
`python -m unittest -v` after changes. Run the native export test when changing
rendering, audio or QA.

For Antigravity Web Remote Agents, run production directly through
Antigravity's agent (`gremlin-texts` skill, `generate_image`, multimodal
`view_file` inspection, and `python -m gremlin` subcommands) instead of Codex
CLI. Move any images generated into the conversation artifact directory into
`.private/<job>/` and remove the artifact copies so intermediate media never
leaves `.private/`. Do not claim real-time 1x playback reviews on headless
remote VMs unless actually performed; record unavailable checks honestly in
`review.json`.

# RiseCircle working rules

Owner direction from 13 December 2026: work locally only. Use scripts/verify locally. GitHub Actions and hosted checks are deferred by owner choice. Do not use remotes, branches, pushes or pull requests.

UI draft set aside in ui-draft/. Review it when a step includes UI.

For any Android UI work, read [DESIGN.md](DESIGN.md) first. Act as lead product designer and senior Android UI engineer. Own the design decisions. Follow the PRD, current step, consent rules and security boundaries. Use the three reference screens to review consistency. Backend, database and logic-only tasks skip the design pass.

Do not run Gradle, Android builds or Android-inclusive verification in the assistant sandbox. Give the owner exact PowerShell commands for local execution. For UI changes inspect actual captures when supplied, critique them and iterate. Label mockups clearly and disclose missing screenshot evidence.

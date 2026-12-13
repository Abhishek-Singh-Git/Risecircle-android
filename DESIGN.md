# RiseCircle design guide

Friends, couples and groups choose how to support each other. Make one helpful next step easy to find. Give private progress room to breathe. This guide authorizes no feature, route, notification, sharing rule or unapproved PRD decision.

## Visual language

The signature is an open ring of friends. Small connected circles gather around a shared centre. Use it in the mark and around the shared landscape. It represents companionship, never presence, availability, monitoring or a measured score. Warm paper, ink, illustrated hills, generous spacing and simple editorial lists keep the app calm.

| Role | Light | Dark |
| --- | --- | --- |
| Background | #FAF6EF | #171613 |
| Surface | #FFFFFF | #22201C |
| Primary | #2F5D46 | #8FC3A3 |
| Accent | #B4532A | #E8956B |
| Highlight | #E0A43A | #E0A43A |
| Text | #23211E | #F2EDE4 |
| Supporting text | #6B655C | #C8BFB2 |
| Error | #A63D40 | #FFB3B4 |

Use explicit Material 3 roles. Disable dynamic colour. Amber is decorative or paired with dark ink. Check 4.5:1 contrast for body text and 3:1 for large text and essential graphics. Adjust shades only for contrast. No blue, neon, purple gradients, glow, glass, emoji icons or repeated card grids.

Bundle Fraunces 600 for headings and DM Sans 400/600 elsewhere. The fonts in res/font are static instances from Google Fonts, with SIL Open Font Licenses in res/raw. Keep type scalable. Use 36/44 sp titles, 24/32 section headings, 16/24 body and 14/20 labels. Use a 4 dp baseline, 8 dp spacing increments, 24 dp page margins, 24 dp illustration corners and 16 dp control corners. Use 2 dp rounded outline icons, with 48 dp minimum touch areas. Keep a single primary action per screen. Use flat rows and fine dividers for lists.

## Reference screens

The debug-only samples are a design review, with fictional content. They have no connection to accounts, business actions or the navigation graph.

- Today centres the next private goal. Show confirmed daily progress and a quiet streak. Pending offline work never counts as verified. Respect local-day conflicts.
- Circle shows only authorized members and voluntary support. Keep private goals, proof, device activity and monitoring out of shared surfaces. Show the recipient before sending support.
- Rankings shows movement with words, plus current week, provisional status and a score explanation. Show unknown usage explicitly. Distinguish verified from unreviewed wins and explain the three-win daily cap. Never infer zero or invent a tie rule.

## Interaction and accessibility

Celebrate a confirmed milestone once with a short ring expansion and a plain sentence. Use 160-220 ms transitions, no looping decoration. Respect system animation scale and offer the final state immediately with reduced motion. No shaming, artificial urgency, endless feeds, intrusive notifications or streak threats.

Loading preserves layout and announces once. Empty states explain the next step. Errors preserve safe input and offer one recovery action. Offline states label stale data and pending actions. Hide sensitive content immediately on lost authority. Recovery and consent controls take priority over engagement.

Expose headings, progress and movement to TalkBack in reading order. Hide decorative art from accessibility. Label interactive icons, never rely on colour alone, support keyboard focus, wrap long names and stack rows at large font scales. Respect edge insets and scroll on compact screens.

## Review workflow

Start with the shared theme and components. Compare every new screen with Today, Circle and Rankings. Check loading, empty, error, offline and denial states in both modes. Review narrow and wide phones, 200% font size, TalkBack, reduced motion and real screenshots. Fix clipping, contrast, hierarchy and unclear actions before approval. Record any missing device evidence honestly. Follow AGENTS.md for local builds. Stop after these references for owner feedback.

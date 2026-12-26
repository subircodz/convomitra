# CONVOMITRA Dashboard Design Direction

## Product feel

The dashboard should feel like a premium personal communications workspace: calm, quick to scan, trustworthy, and conversational. It may borrow broad usability ideas from messaging products, but it must not reproduce WhatsApp's logo, exact screen layouts, iconography, or distinctive branded elements.

## Brand identity

- Name: CONVOMITRA
- Tagline: Your conversations. Your voice. Your AI.
- Descriptor: Your Personal AI Communication Agent
- Mark: \`assets/brand/convomitra-mark.svg\`
- Brand motif: connected conversation shapes, representing a bridge between a person and their conversations.

## Visual system

| Token | Value | Use |
| --- | --- | --- |
| Ink | \`#101C2C\` | Primary dark surfaces and navigation |
| Deep slate | \`#192A3A\` | Elevated dark surfaces |
| Teal | \`#168D83\` | Primary action and selected states |
| Mint | \`#38D6B0\` | Highlights and positive activity |
| Warm white | \`#F3F6F4\` | Main light surface |
| Muted slate | \`#718096\` | Secondary text |
| Border | \`#DCE5E2\` | Dividers and control boundaries |
| Warning | \`#C88736\` | Caution and attention states |
| Danger | \`#C6535B\` | Emergency stop and destructive actions |

Use teal and mint as accents, not as large saturated backgrounds. Keep the overall interface restrained and high contrast.

## Layout direction

### Desktop

- Narrow left navigation rail with original CONVOMITRA mark.
- Main workspace with a clear page title and contextual actions.
- Optional right-side details panel for selected groups, contacts, or activity.
- Consistent spacing, aligned controls, and generous readable content width.

### Mobile

- Single-column layout.
- Compact top bar with brand mark and global automation state.
- Bottom navigation or a compact menu for primary sections.
- Full-width forms with touch-friendly controls.
- Emergency stop remains easy to find without being visually confused with ordinary actions.

## Core screens

1. **Overview:** actual automation state, recent activity, configured groups, approved contacts, and clear warnings.
2. **Group rules:** allowed groups, required keywords, matching mode, schedule, timezone, and enable/disable control.
3. **Contacts:** approved personal contacts, sender classification status, and revoke action.
4. **Conversations:** conversation history and assistant proposals, with no automatic unsolicited follow-ups.
5. **Activity:** searchable audit events with reason codes and timestamps.
6. **Safety:** emergency stop, cooldowns, and operational status.
7. **Settings:** model configuration, data retention, language preferences, and provider status.

## Keyword editor behavior

- Default required entries: \`Demo\` and \`Python\`.
- The owner can add, remove, or edit entries.
- All configured entries are required in the same message.
- Support multi-word phrases such as \`Gen AI\`.
- Matching is case-insensitive and uses whole-word or whole-phrase boundaries.
- Display a plain-language preview, for example: \`Message must contain: Tomorrow AND Gen AI\`.
- Empty keyword lists and duplicate entries must be rejected.
- Clearly explain that editing the rule does not grant access to additional groups or override the schedule.

## Interaction and safety

- Show the real persisted state. Never display mock activity as if it were live.
- Distinguish enabled, paused, disconnected, and error states using text as well as color.
- Confirm high-impact actions such as removing a group or contact.
- Emergency stop must be immediate, prominent, and unambiguous.
- Never imply that a WhatsApp connection is supported until provider capability and account eligibility are verified.
- Use accessible keyboard focus, contrast, labels, and touch targets.

## Implementation boundary

This document is a design specification, not a claim that the dashboard exists. UI implementation belongs to the dashboard phase after configuration and persistence interfaces are ready.

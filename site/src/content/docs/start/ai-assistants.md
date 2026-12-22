---
title: Ask Claude or ChatGPT
description: Connect Claude or ChatGPT to your Movetrics Cloud workspace to ask questions about recordings and results in plain language. For asking questions, not for building software.
---

Ask questions about your recordings and results in plain language. An AI assistant connected to Movetrics Cloud can list your recordings and results, read raw samples and prepare printable reports.

The connection **only reads** unless you allow changes when you connect. Then, if your role is owner, administrator or practitioner, the assistant can also rename a recording, set its athlete, add a note, move it to the trash and bring it back, and save report templates. Every change can be undone in Account, under Connect other apps, and the trash keeps a recording for 30 days. The connection uses an MCP connector: MCP (Model Context Protocol) is a standard way for AI assistants to use outside services.

**You need:** a Movetrics Cloud account, and Claude or ChatGPT with custom connectors (in ChatGPT: developer mode connectors). To build your own program instead, see [Build with an AI assistant](../build-with-ai/); there, a second connector (`https://developers.movetrics.com/mcp`) lets the assistant search these docs.

## Connect

1. In Claude (Settings → Connectors → Add custom connector) or ChatGPT (developer mode connectors), add `https://beta.movetrics.com/api/mcp`.
2. Sign in with your Movetrics account when asked.
3. Ask, for example: "Compare the jump heights of athlete A-7KQ2M4XD over the last month and show the change."

**You should see:** the assistant looks up your recordings and answers with your results.

## What the assistant sees

- Athlete codes, not names.
- Results with the method and engine version that computed them.

If the assistant computes something itself from raw samples, it is asked to say so and to show its value next to the engine's.

**Tested on:** Claude, on 17 Oct 2026, by the Movetrics team.

## Where to go next

- [Excel in 5 minutes](../excel/): the same results in a spreadsheet.
- [Why you can trust it](../../concepts/tested/): what each number rests on.

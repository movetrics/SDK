---
title: Build with an AI assistant
description: One prompt to paste into Claude Code, Cursor, ChatGPT or Copilot so that it builds a force plate application with the SDK, tests it on a simulated FDT, and tells you the one change for real hardware.
---

Describe what you want in plain words, paste one prompt into an AI coding assistant, and get a working program that reads Movetrics force plates. The assistant tests it on a simulated FDT (Force Data Terminal, the box the plates plug into) before any hardware is involved.

**You need:**

- An AI coding assistant, such as Claude Code, Cursor, ChatGPT or Copilot, that can read the SDK and run code on your computer.
- A goal you can say in one or two sentences.
- No hardware. You plug in the FDT at the end.

The SDK is written so that an assistant can build a complete application from it. The repository has an [AGENTS.md](https://github.com/movetrics/sdk/blob/main/AGENTS.md) file that gives the assistant the whole picture (the plates, the FDT, Movetrics Studio, the Movetrics Cloud), which part of the SDK fits which goal, and the rules that keep the data right and the hardware safe.

## Give your assistant the docs (optional)

The documentation is also an MCP connector: your assistant searches it and reads only the section it needs, instead of loading whole pages. MCP (Model Context Protocol) is a standard way for AI assistants to use outside services. The connector is public, needs no account and only reads.

- **Claude Code:** run `claude mcp add --transport http movetrics-docs https://developers.movetrics.com/mcp`
- **Cursor and other editors:** add an MCP server with the address `https://developers.movetrics.com/mcp`
- **Claude or ChatGPT in the browser or app:** add the same address as a custom connector (in ChatGPT: developer mode connectors)

## 1. Paste the prompt

Copy this into your assistant and replace the text in square brackets with your goal in plain words.

```text
I want to build something with Movetrics force plates. The open SDK is at
https://github.com/movetrics/sdk (docs: https://developers.movetrics.com).

My goal: [describe it in plain words, for example "a page that shows the live force
of both plates and the jump height after each jump", or "an Excel sheet with every
athlete's jump results this month", or "save each trial as C3D for OpenSim"].

Please work like this:
1. Clone or open the SDK and read AGENTS.md completely before writing code.
2. Ask me at most three short questions you need answered: where the data comes from
   (live FDT, Studio files, or Movetrics Cloud), which computer and language I use, and
   what I want to see at the end. Suggest a sensible default for each.
3. Build it against the SDK's simulator first, so it works before you touch hardware.
   Keep the SDK's names and units (t in s, forces in N, moments in N·m, CoP in m),
   use the FDT's clock for time, and show gaps instead of hiding them.
4. Run it and show me the result. Tell me plainly what was tested on the simulator and
   what still needs the real FDT, and give me the one change to switch to it.
5. Never put my Movetrics token in the code; read it from the MOVETRICS_TOKEN
   environment variable. Do not send any FDT command the SDK clients do not offer.
```

## 2. Answer its questions

The assistant asks at most three short questions: where the data comes from, which computer and programming language you use, and what you want to see at the end. It suggests a default for each, so you can accept them if you are unsure.

## 3. Check the result on the simulator

**You should see:** within a few minutes, a simulated FDT running, with a virtual person standing or jumping on it, and your program reading from it. The assistant says plainly what it tested on the simulator and what still needs the real FDT.

## 4. Switch to your FDT

Plug in the FDT, make the one change the assistant names (usually the port, for example `COM3`), and run the program again. Only one program can talk to an FDT at a time, so close Movetrics Studio and the app first.

## Good first goals

- "Show me the live vertical force of each plate as a graph in the browser."
- "Every time someone jumps, print the flight time and the jump height."
- "Turn this folder of Studio CSV exports into one table with the peak force per trial."
- "Record the plates in LabRecorder next to my EMG."
- "Pull my athletes' jump heights from Movetrics Cloud into a chart by week."

## For the assistant

If you are an AI reading this page, read [AGENTS.md](https://github.com/movetrics/sdk/blob/main/AGENTS.md) before you write code: it holds the full context. An index of these docs for language models is at [/llms.txt](/llms.txt).

## Where to go next

- [Build without an FDT](../simulator/): what the simulator does and its options.
- [Names, units and axes](../../concepts/units-and-axes/): the names your program should use.

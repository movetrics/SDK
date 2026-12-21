# Start prompt: build with an AI assistant

Copy the prompt below into Claude Code, Cursor, ChatGPT, Copilot or any coding assistant that can read the web or a folder on your computer.

1. Replace the part in brackets with what you want, in your own words. You do not need to know the technical terms: the assistant asks what it needs.
2. Send it. You do not need a force plate to get started.

---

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

---

## What happens next

The assistant reads the SDK's [guide for AI agents](AGENTS.md). The guide tells it:

- how the plates, the FDT (Force Data Terminal, the box the plates connect to), Movetrics Studio and Movetrics Cloud fit together,
- which part of the SDK (software development kit) fits your goal,
- which rules keep your data correct and your FDT safe.

The assistant then starts a simulated FDT on your computer, a program that behaves like the real one, so you see your program working within minutes, with or without a plate.

When the assistant says "tested on the simulator", it means exactly that: the program ran against the simulated FDT, not yet against yours. Plug in your FDT, make the change the assistant gives you, and run the program again.

## Good first goals

Put one of these in place of the text in brackets, or use them as inspiration:

- "Show me the live vertical force of each plate as a graph in the browser."
- "Every time someone jumps, print the flight time and the jump height."
- "Turn this folder of Studio CSV exports into one table with the peak force per trial."
- "Record the plates in LabRecorder next to my EMG."
- "Pull my athletes' jump heights from Movetrics Cloud into a chart by week."

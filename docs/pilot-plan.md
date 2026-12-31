# Implementation plan for the pilot

**Goal:** each researcher can talk to the simulated patient for up to 30 minutes in the browser, with either voice model,
and finds the recording and the transcript on the recordings page afterwards. Target: between 4-Jan-2027 and 11-Jan-2027.

What the app has to do is in [requirements.md](requirements.md). This plan says how we build it and in which order. It is
public, so the patient's texts and the study design stay out of it.

## How it fits together

```mermaid
flowchart LR
  B[Browser] <-->|audio and status| S[Our server]
  S <-->|audio| V[Voice model on Azure]
  S -->|recordings, details, comments| D[(Storage in Sweden)]
  D -->|patient's texts, panel texts| S
  S -->|finished recording| T[Azure Speech]
  T -->|transcript| S
```

| Part | Choice | Why |
|---|---|---|
| Server | Python with FastAPI and Pydantic AI | Pydantic AI is confirmed, and its documentation covers this setup |
| Interface | Next.js, built as static pages, with the look, dialogs and DE/EN switch of `agent-ui` | Our server delivers the pages itself, so there is one address and one thing to deploy |
| Hosting | Azure Container Apps in Sweden Central, always on, exactly one instance | A running call lives in the memory of the server that holds it |
| Storage | One storage account: files with versions for recordings, transcripts and texts, tables for the list of conversations and the comments | A few hundred rows need no database server |
| Build | GitHub tests every change and builds a public image. Deploying is done by hand | The image holds no secrets and no study texts, and no technical account may deploy for us |
| Keys | Secrets of the Container App | Our account cannot assign roles on Azure. Before the study, ZID should replace the keys with roles |

From the vaccination training tool we take the rules that make a persona sound like a person: short answers, one thing at a
time, and reacting to how she is treated. Its audio code does not fit, because there the browser talks to Azure directly.

## How a call works

1. The browser sends the microphone in small pieces, 50 a second, silence included.
2. The server passes them to the voice model and plays the answers out at speaking pace. It therefore always knows what the
   clinician has heard, and the browser works the same with both models.
3. The server puts both sides on one timeline, clinician left, patient right, and saves the new part every 10 seconds. If the
   server fails, at most 10 seconds are lost.
4. At the end it builds one lossless audio file, checks its length and sends each side to Azure Speech. The transcript should
   be on the recordings page about 10 seconds later.

**Taking turns.** GPT-Live-1.2 decides by itself when to stop and when to wait. GPT-Realtime-2.1 needs a rule of our own:

- Less than 0.6 seconds of speech over the patient is a "mhm". She talks on, and it gets no answer.
- From 0.6 seconds on, it is an interruption. She stops, and the part nobody heard is thrown away.
- If the clinician talks on before the patient has started, the answer she was about to give is dropped.

**Short breaks.** If the browser loses the connection, the server keeps the voice model on the line and sends silence. The
browser reconnects by itself. After a reload, one click on "Continue" is needed, because browsers only play sound after a
click. After 2 minutes the server ends the call.

**Counting turns.** A turn is everything one person says until the other one speaks. "Mhm" and similar sounds do not count.

**Staying in role.** In 1 to 3 % of its answers, GPT-Realtime-2.1 first says a sentence of its own, such as "This is important,
let me think about it". Azure marks that part, and the server leaves it out.

## What the prototype showed on 30-Dec-2026

| | GPT-Realtime-2.1 | GPT-Live-1.2 |
|---|---|---|
| Works through Pydantic AI and a server in the middle | yes | yes |
| Patient says "Hallo" first | after 0.6 to 0.8 s | after 0.9 s |
| Patient answers | after 1.4 to 1.8 s | after 1.5 to 2.4 s |
| "Mhm" while she talks | default: she stops. Our rule: she talks on | she talks on |
| Real interruption | she stops after 0.8 s (our rule) | she stops after 1.4 s |
| Clinician pauses for 2.5 s after a full sentence | she may say "Okay" | she may say "Okay" |

This was one short conversation per setting with a synthetic voice on a laptop. The last row can only be improved for
GPT-Realtime-2.1, by letting her wait longer. That makes all her answers slower, so the researchers should judge it by ear.

## Steps

The riskiest parts come first. The patient's texts are written alongside steps 1 to 3 and stay outside this repository.

### 1. Talk to the patient on a laptop

- **Build:** the server with both models, the turn rule, recording, the 30-minute limit, breaks and the filter note. A bare
  test page with a microphone check. A fake voice model, so that the automatic tests need no Azure.
- **Done when:** a person has talked to both models in the browser, with and without a headset, and "mhm", pauses and
  interruptions work well enough. The recording has both sides from start to end.

### 2. The same on Azure

- **Build:** storage, hosting, Azure Speech and all model deployments as Bicep files. Saving every 10 seconds, transcripts
  after the call, and the GitHub workflow. Until there are access codes, only the project lead's internet address gets in.
- **Done when:** a full 30-minute call with each model runs on the deployed app, with a complete recording and transcript.
  Restarting the server during a call leaves a usable recording.

### 3. The full interface

- **Build:** access codes, the four screens, the popup for the voice model with the choice shown during the call, the panels
  that open with a click, the note 5 minutes before the end, both languages, the note for phones, and the recordings page
  with player, transcript and comments.
- **Done when:** the whole flow works in Chrome, Edge, Safari and Firefox in both languages. Before a valid code, only the
  welcome text is sent. The patient's texts never appear in what the browser receives.

### 4. Tests and handover

- **Build:** a run of the existing scripted conversations through the finished app with both models, the break tests below,
  one code per researcher and a one-page guide.
- **Done when:** every test conversation is on the recordings page, complete and with a transcript, and each researcher has a
  code that works.

## Tests

| What | How |
|---|---|
| Server logic | Automatic tests with the fake voice model on every change |
| Conversations | 14 scripted conversations per model through the real app, compared with the earlier results |
| Breaks | Connection cut for 10 seconds, page reloaded, connection gone for 3 minutes, server restarted during a call |
| Length | One full 30-minute call per model on Azure |
| Access | Wrong codes, the recordings page without a code, a search for the patient's texts in the browser's traffic |
| Real voices | "Mhm", long pauses, interruptions, quiet speech, dialect |

## What is needed from people

| When | What | From |
|---|---|---|
| Step 1 | About 15 minutes of talking to the patient, with and without a headset | project lead |
| Before step 2 | A yes to the new Azure parts: storage account, Container Apps environment with logs, and the app. About $12 to $24 a month, plus roughly $2 per full conversation | project lead |
| Step 3 | A look at the screens and the panel texts. NIMH lists no German version of the ASQ, so the German questions need a clinician's check | project lead, clinicians |
| Step 4 | Handing out the codes | project lead |

## Risks

| Risk | What we do |
|---|---|
| Azure may cut long connections. It documents a limit of 240 seconds for requests and does not say whether it applies to a running audio connection | Test it in step 2. If it happens, the browser reconnects as after a short break and the call goes on |
| Without a headset, the patient may hear herself and stop | Echo cancellation in the browser and the hint to use headphones, tested in step 1 |
| Slow internet. The audio needs about 0.4 Mbit/s in each direction | If testers have trouble, we compress the audio |
| Deploying a new version ends running calls | The server shows how many calls are running. We deploy only when there are none |
| GPT-Live on Azure needs a workaround in Pydantic AI, and an update could break it | Package versions are fixed in the lock file. Updates happen on purpose, followed by the scripted conversations |

## Not in the pilot

Participants' codes, the real survey link (a placeholder is shown), rules on how long recordings are kept, further patients,
roles instead of keys, and phones.

## Where things go

```
server/             FastAPI app
  voice.py          both voice models behind one interface
  call.py           one running call: speaking pace, turn rule, breaks, time limit
  recorder.py       timeline, saving in pieces, final audio file
  transcripts.py    Azure Speech, both sides in order, counting turns
  storage.py        files and tables
  access.py         codes and login
  main.py           routes
  tests/
web/                Next.js interface
infra/              Bicep files
```

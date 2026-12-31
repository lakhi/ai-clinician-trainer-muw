# Requirements

Working list. Nothing is locked until its status is **confirmed**.

- **confirmed**: decided by the project lead
- **proposed**: a recommendation that still needs a yes
- **open**: needs a decision, an answer or a test first
- **later**: decided when the study is prepared. The pilot for the research team comes first

This file is public. Persona content, vignettes and study design do not belong here.

## Language

| Requirement | Status |
|---|---|
| The interface is available in German and English, with an always visible DE/EN switch as in `agent-ui` | confirmed |
| German is the default. English can be linked with `?lang=en` | confirmed |
| The switch changes the interface only (panels, buttons, messages), never the conversation | confirmed |
| The patient answers in the language the clinician speaks and follows a switch | confirmed, needs a test |
| German is the main language: German persona, prompts and tests come first | confirmed |

`agent-ui` defaults to English and fixes the page language to `en`, so both need changing when we reuse its switch.

## Flow

| Requirement | Status |
|---|---|
| Screen 1, landing page: a welcome text and the code entry. After a valid code, the instructions panel with the ASQ information and a "Next" button appear on the same page | confirmed |
| Screen 2, patient information: a short text with the setting, meaning where the clinician works, and the parts of the vignette the researchers select, "Start conversation" button | confirmed |
| Screen 3, conversation: the live conversation with an end button | confirmed |
| Screen 4, thank you: a thank-you text and a link to the survey. Researchers also get a link to the recordings page | confirmed |
| The landing page asks for nothing but the code | confirmed |

## Voice models

| Requirement | Status |
|---|---|
| The pilot offers two voice models, speech in and speech out: GPT-Realtime-2.1 and GPT-Live-1.2 | confirmed |
| "Start conversation" opens a popup where the researcher picks one of the two. The conversation then starts | confirmed |
| The chosen model is shown on the screen | confirmed |
| The researchers decide after the pilot which model the study uses | confirmed |
| Participants in the study get no popup. The model is fixed for them | confirmed |
| Both models use the same persona, so that the comparison is fair | confirmed |
| Both models use the same voice, `marin`, so that only the models are compared | confirmed |
| GPT-Live-1.2 hands harder tasks to GPT-6.3 Astra with medium thinking, also EU-only | confirmed, tested on 30-Dec-2026 |
| GPT-Live-1.2 works on our Azure account through Pydantic AI, EU-only | confirmed, tested on 29-Dec-2026 |
| Both models run through our own server: browser, our server, Azure. The server records both sides and ends the call | confirmed |

Pydantic AI 2.85.0 rejects its Azure provider for GPT-Live, so its normal OpenAI connection is pointed at our Azure
address. The route through our own server is needed because on a direct browser connection to GPT-Live, Azure sends the
full prompt to the browser when the call starts. The filter that prevents this for GPT-Realtime does not exist there.

## Conversation

| Requirement | Status |
|---|---|
| Live voice conversation with one simulated patient | confirmed |
| Works on laptops and desktops in current versions of Chrome, Edge, Safari and Firefox. On a phone, a note asks people to switch to a computer | confirmed |
| No fixed target for how quickly the patient answers. The researchers judge it by feel | confirmed |
| The patient stops when she is really interrupted, but not for a quiet "mhm" or a cough, and she does not jump in when the clinician pauses to think | confirmed, tested with a real voice on 31-Dec-2026 |
| Ends after 30 minutes at the latest, enforced by the server. An end button is always visible | confirmed |
| Required microphone check on screen 2, with a hint to use headphones. "Start conversation" becomes active only once the app hears the person | confirmed |
| After a short break, the conversation continues: our server keeps the patient's session open for 2 minutes, and it stays one recording. After that, or if Azure fails, the person starts over with a new recording | confirmed |
| If a safety filter blocks a reply, a short neutral note asks the clinician to ask again, and the recording is marked. If the filter ends the call, the person starts over | confirmed |
| The patient speaks first, with a quiet "Hallo" | confirmed |
| No live transcript on the screen, so that both voice models give the same experience | confirmed |
| During the conversation, the ASQ information and the patient information are closed and open with a click | confirmed |
| No clock. A quiet note appears 5 minutes before the end | confirmed |

A short break only cuts the connection between the browser and our server. The session between our server and Azure stays
open, so the patient keeps the whole conversation.

## Patient persona

| Requirement | Status |
|---|---|
| Written as a specification in its own file, stored in our Azure storage and not in this repository. Every change is kept as a version, and it can be changed without rebuilding the app | confirmed |
| What participants see, what only the patient knows, and what neither is told are kept in separate files | confirmed |
| The persona and prompt never reach the browser | confirmed |
| Stays in role and never coaches the clinician | confirmed |
| About sensitive details, the patient says only what is in the vignette | confirmed for the pilot, clinicians are asked |

## Data

| Requirement | Status |
|---|---|
| Audio of both sides is stored. This is the critical data | confirmed |
| Every conversation gets a transcript of both sides, with both voice models | confirmed |
| Azure Speech in Sweden Central (MAI-Transcribe-2.5) turns the finished recording into text right after the call, the same way for both models. GPT-Live's own transcript is saved as well | confirmed, tested on 30-Dec-2026 |
| Transcripts are never shown during the conversation, only on the recordings page | confirmed |
| All processing and storage stays in the EU. No Global deployments | confirmed |
| Data is stored under a code, without names or email addresses. Only the recordings page shows the names of the researchers | confirmed |
| Each recording is stored with the voice model, the persona version, the duration, the number of turns and the status | confirmed |
| How long recordings are kept, and who besides the researchers may access them | later |

## Recordings in the pilot

| Requirement | Status |
|---|---|
| The researchers can access all saved recordings on a page of the app, their own, each other's and those of the participants. Right after a test, they can check there that theirs was saved | confirmed |
| The page opens only with a researcher's access code, never with a participant's | confirmed |
| It is a simple table, newest first: time (for example "11:49 AM, 31-Dec-2026"), voice model, person (known from the code), length, number of turns, status, recording, transcript and, as the last column, comments. The status is complete, stopped midway or blocked by the filter | confirmed |
| A recording button opens a small popup: play and pause, 15 seconds back and forward, and a slider | confirmed |
| A transcript button opens a large popup with the transcript, so that recordings can be browsed without listening | confirmed |
| Every researcher can comment on every recording, in plain text. Comments are kept separately with name and date, so nobody overwrites another one | confirmed |
| A test runs exactly as it would for a participant, including failed attempts and conversations that stop midway. Only the popup and the recordings page are extra | confirmed |
| Every attempt is saved as a recording of its own. None overwrites another | confirmed |

## Access

| Requirement | Status |
|---|---|
| The pilot is not open to everyone who has the link | confirmed |
| A code is entered on the landing page. No full login system | confirmed |
| Each researcher gets a long random code of their own. The server checks the code on every request and blocks it for a while after several wrong tries | confirmed |
| Which code participants use, and how recordings are matched with the survey | later, with the survey |
| Researchers can have as many conversations as they like. Participants get one completed conversation, with up to 3 new attempts if it breaks off | confirmed |
| No spending limit, only a warning | confirmed |
| Panel texts are sent only after a valid code | confirmed |

## Technology

| Requirement | Status |
|---|---|
| Pydantic AI runs the live voice session on the backend | confirmed |
| The app uses it through one small module of its own | confirmed |
| Whether to freeze the software versions for the study | later, when the pilot is locked |
| Its built-in transcription is switched off for GPT-Realtime-2.1, because Azure Speech transcribes after the call | confirmed |
| The code in this repository is licensed under MIT | confirmed |

## Safety of participants

| Requirement | Status |
|---|---|
| The instructions panel prepares participants for the conversation. Debriefing and support contacts, if wanted, go at the end of the survey | confirmed |

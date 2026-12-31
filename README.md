# AI Clinician Trainer

A web app for practising difficult conversations. Junior doctors and medical students talk, by voice, with an AI-simulated adolescent patient and practise asking about suicidal thoughts, guided by the [Ask Suicide-Screening Questions (ASQ) Toolkit](https://www.nimh.nih.gov/research/research-conducted-at-nimh/asq-toolkit-materials).

The simulated patients are entirely fictional.

**Status:** in development. The voice part already runs on a laptop, see [server/README.md](server/README.md). What comes next is in the [pilot plan](docs/pilot-plan.md).

## Not a crisis service

This is a training tool for health professionals. It does not offer advice or support, and it must not be used to assess real patients.

If you or someone you know needs help:

- **Austria:** Telefonseelsorge 142, Rat auf Draht 147 (children and young people), emergency 144
- **Other countries:** [findahelpline.com](https://findahelpline.com)

## What is not in this repository

This repository is public, so it holds code and harmless sample data only. The following must never be committed, not even briefly, because git history keeps deleted files:

- real personas, case vignettes and system prompts
- recordings, transcripts and any other participant data
- participant and access codes
- keys, passwords and filled-in configuration files

`.gitignore` blocks the usual places and file types for these. It is a safety net and does not replace checking what you commit.

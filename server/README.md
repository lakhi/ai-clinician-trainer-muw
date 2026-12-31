# Server

Runs the calls between the browser and the voice model, records both sides and delivers the pages. How it works and why is
in the [pilot plan](../docs/pilot-plan.md).

## Try it on a laptop

Needs [uv](https://docs.astral.sh/uv/).

```bash
cd server
./dev.sh fake     # without Azure: a soft tone answers instead of the patient
./dev.sh          # with the voice models on Azure, after `az login`
```

Then open http://localhost:8000. Recordings are saved in `server/recordings/`, which git ignores.

Without further settings, the voice model plays the [sample patient](../personas/sample-patient.md). Another one can be given
with `PATIENT_FILE=/path/to/patient.md ./dev.sh`. Real patients never belong in this repository.

## Check the code

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

The tests need no Azure. Their clock jumps ahead instead of waiting, so a call of 30 minutes takes about two seconds.

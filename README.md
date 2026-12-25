# Before the Van Leaves

A Hindi voice check for one fictional warranty repair. A technician leaves with a replacement board. If it was installed, the desk needs the removed board back. Otherwise it needs the unused replacement. Correcting the report changes the next question.

## Run locally

Use Python 3.10+ and Chrome. From the repository root run the following in a virtual environment.

~~~sh
python -m pip install "requests>=2.32.4,<3"
python handover.py
~~~

Open [the local desk](http://127.0.0.1:8741). The offline path works without an account. Try **Not installed**, confirm, then **Installed**, confirm, then **Courier ko diya** and confirm again. The handoff stays pending. Reset to clear history.

## Speech mode

Set the server process environment variable `SARVAM_API_KEY` from your secret manager before starting the app. Keep the key out of the repository and browser. [Saaras](https://docs.sarvam.ai/api-reference/speech-to-text/transcribe) transcribes a short WebM clip. [Bulbul](https://docs.sarvam.ai/api-reference/text-to-speech/convert) speaks the current question when you click **Hear in Hindi**. These calls consume credits. Use synthetic reports only. The service receives the audio or prompt. This app does not save either to disk.

Allow microphone access, click **Record reply**, say “बोर्ड नहीं लगाया” or “Installed”, stop and check the transcript. Edit it if needed. Choose **Review answer** and confirm only if the next step makes sense. Try “In the van” or “Courier ko diya” to report custody.

## Scope and checks

This is an early, turn-based local prototype with an explicit vocabulary. Free speech can be misinterpreted. It uses two speech APIs and local rules. Hosted Voice Agents, warehouse integration and audited job history are future work. No voice input establishes receipt, sends a message or changes a bill. Do not expose the local server publicly.

~~~sh
python review_cases.py
python -m unittest -v test_handover
~~~

The first command writes a local CSV with 22 synthetic routing cases, including policy and invoice scenarios beyond the current screen. The second tests the turn logic and mocked speech boundary. Neither suite measures field accuracy.

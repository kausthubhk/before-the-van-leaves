# Before the Van Leaves

A service desk needs to know which board should come back from a warranty repair. If the technician installed the replacement, track the faulty original. If the repair fell through, track the unused replacement. A correction changes the question, the return label and the part a warehouse receipt must match.

## Run locally

Use Python 3.10+ and Chrome. In a virtual environment at the repository root, run

~~~sh
python -m pip install "requests>=2.32.4,<3"
python handover.py
~~~

Open [the repair desk](http://127.0.0.1:8741). The typed demo works without an account. Use fictional records only.

## Try a handover in one minute

On **Job 042**, choose **Reset job** if someone has used it before. Tap each example and choose **Confirm report** after checking the proposed next question. For typed replies, choose **Review answer** first.

| Step | What to check |
|---|---|
| Not installed | The desk asks about the unused replacement, NEW-042. |
| Installed | The correction switches the expected return to OLD-042. Replace any earlier label using **Copy return label**. |
| Courier ko diya | The warehouse owns the next check. The receipt stays pending. |
| Enter receipt job 042 and SKU NEW-042, then **Check receipt** | The wrong part produces a mismatch. |
| Repeat with 042 and OLD-042 | The simulated receipt matches. Reload to see both scans and the correction in history. |

**Job 043** waives the original board return. An unused replacement still needs to come back. **Job 044** starts with a wrong-part scan. Check the original board code before entering a corrected receipt.

## Optional speech and translation

Set the server process environment variable `SARVAM_API_KEY` from your secret manager before starting. Keep the key out of the browser and repository. Each service call uses credits.

- **Hear in Hindi** uses [Bulbul](https://docs.sarvam.ai/api-reference/text-to-speech/convert) for the current Hindi prompt. Stop playback before replying.
- **Record reply** sends up to 12 seconds of WebM audio to [Saaras](https://docs.sarvam.ai/api-reference/speech-to-text/transcribe). Allow microphone access, say “बोर्ड नहीं लगाया”, stop and check the transcript. Correct it before reviewing. A second report of “बोर्ड लगाया” changes the expected part.
- **Translate** sends only the fixed Hindi prompt to [Sarvam Translate](https://docs.sarvam.ai/api-reference/text/translate-text) for a Marathi, Tamil or Kannada reading aid. Compare it with the original. Translation does not change the job or enable speech input in those languages. Six live translations exposed ambiguous words for “board”. The revised prompt specifies an electronic circuit board and rejects several ambiguous terms. This conservative filter can suppress valid translations. The revision still needs live testing and speaker review.

## Data and limitations

The server stores structured job snapshots, timestamps, role labels, receipt entries and event fingerprints in SQLite at ~/.before-van-leaves.sqlite3. Set VAN_DB_PATH to a fresh writable file path before launch for a separate session. Reset appends a training event and retains history. The app does not store raw audio or transcripts on disk. If another tab changes a job, refresh and review it again.

This local prototype uses explicit phrase rules. Free speech can be misunderstood. Verify the proposed change and job number. The warehouse form simulates an independent record in the same session. There is no authentication, physical verification, billing, stock write or hosted voice agent. Keep the development server private.

## Check the build

~~~sh
python review_cases.py
python -m unittest discover -v
~~~

The first command writes a CSV with 22 synthetic routing cases, including invoice scenarios beyond the screen. The tests cover corrections, concurrent sessions, retries, receipts, waivers and mocked API boundaries. They do not measure accuracy in the field.

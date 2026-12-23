# Optional deployment on Modal

The app runs locally without a hosting account. This optional launcher publishes a public copy to a Modal workspace and may incur charges.

## Publish from Windows

1. From the repository root, locate `Deploy.cmd`. Use Python 3.12 or 3.13 with the `python` command available.
2. Create a dedicated Gemini key at https://aistudio.google.com/apikey. Keep the key out of the code, chats and screenshots.
3. Check your Modal and Google quotas and spending limits first. The website is public. Anyone with its URL can make requests against your quotas. The two supplied lecture examples and their captions will be visible. Only publish material you have permission to use.
4. Double-click **Deploy.cmd** or run `.\Deploy.cmd` in PowerShell in the extracted directory. Enter **Y** to publish. Sign in through the Modal browser window on first use. Paste your fresh Gemini API key into the hidden terminal prompt and press Enter. No characters will appear as you type.
5. Leave the window open during the first build. Copy **Website URL** when printed. The script sends one Dijkstra screenshot question to your deployed app and checks for a timestamped reference. This uses your quota. Check the answer yourself before sharing the link.

The launcher creates an isolated Python environment for the Modal client. It stores the key in the Modal secret `lecturelens-rag-gemini`, then creates or updates the `lecturelens-rag` app under the active Modal workspace. Re-run the launcher after edits. Press Enter at the key prompt to reuse the existing secret. Stop the app from the Modal dashboard when you no longer want it online. A new request after inactivity can take longer while the CPU container starts.

## Using the website

- Choose **Open lecture** and paste a YouTube URL with English captions. The Dijkstra and Bellman–Ford examples include saved captions and diagrams.
- Select **Upload** or paste a screenshot in the message box. PNG, JPEG and WebP are supported. Send a photo of a question by itself, or type your own question. Remove the image with the × when changing topics. The image stays attached across follow-ups.
- Use the clock for a specific time such as `10:06` or `606` seconds. You can also follow the player or use the whole lecture. The **Board** button toggles the reference image on a built-in example.
- Click a citation to seek to its passage. Open the YouTube link if embedded playback is unavailable. Links point to the start of the retrieved passage, which can be earlier than the screenshot time. If the model cites no transcript source, related passages are labelled separately.
- When YouTube blocks transcript retrieval, open the same link with an SRT, VTT or transcript JSON file. JSON must be an array with `text`, `start_time` and `end_time` in seconds, as in your original export. The same Python chain answers from imported captions.

## Troubleshooting

- **Request blocked or no English captions** — Attach captions you have permission to use. Uploading a screenshot alone cannot supply a missing transcript.
- **Google rejects the model** — Check which models your Google project offers. The defaults match the original chain. Set `GENERATION_MODEL` to an available Gemini model that accepts images or set `EMBEDDING_MODEL` to `local` in the Modal secret to use MiniLM for vector search. Redeploy with the same secret. The local embedding option still uses Gemini for answers and vision.
- **429** — Check both your provider quota and the website's traffic limits. Avoid sharing a high-usage link without additional controls.
- **Check the deployment** — Visit `/api/status` on the website. Mode `gemini` means the server has a configured key. Only the live question test verifies API access.
- **Model errors** — A timestamp verifies the link target, not the truth of the answer. Inspect the referenced segment, particularly for math or blurry diagrams.

## Architecture and limits

FastAPI serves the web application and forwards every question to `lecture_chain.invoke()`. The six original steps prepare input, rewrite the question with optional image and history, retrieve, generate, format citations and update memory. Retrieval combines timestamped transcript chunks, FAISS, BM25, reciprocal rank fusion, cross-encoder reranking and caption deduplication. The two example vector indexes are stored as numeric matrices and reloaded without pickle. Saved examples include suggestion text only. Answers are generated at request time.

The server receives the last five turns. It removes temporary image files after each request. The browser keeps the active chat and attachment in the tab. Relevant content is sent to Google for processing. Avoid sensitive uploads. YouTube captions and indexes are cached on temporary server storage. Uploaded captions are cached in memory by their contents for up to four recent imports.

This configuration is sized for an interview. It uses one CPU container, two concurrent question slots, 8 requests per minute per client, 100 per day per process and 10 new automatic video imports per day per process. Counters reset when the container restarts and cannot enforce spending limits. Use provider-side limits. Inputs are capped at 5,000 captions, 52,000 caption text characters, 72 chunks and 5 MiB per request. The server accepts compressed screenshots up to 3.3 MB and 12 megapixels. The web client resizes large photos before sending them.

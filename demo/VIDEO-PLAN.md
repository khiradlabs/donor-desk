# Donor Desk demo video

The video is `demo/donor-desk-demo.mp4`. It runs under two minutes. The voice is AI-generated and the title card says so.

It was recorded by script, so it can be rebuilt:

1. `cd demo/video && npm install`
2. Generate the voice clips into `audio_fit/` (one WAV per section id in `segments.json`).
3. `node record.mjs` drives the real pages in Chrome and captures the frames.
4. `node assemble.mjs` joins frames and voice into the MP4.

Every page shown is the real tool running on the organizers' invented sample data. `cards.html` holds the title and explainer cards. `p2-how.html` is the animated diagram for the call list.

## Script

| # | Spoken line |
|---|---|
| 1 | We are Donor Desk. We took two problems: mailed checks, and which donors to call. |
| 2 | Problem one: mailed checks. Dozens arrive a day. Each is matched to a donor and typed in by hand. |
| 3 | Here is how it works. Check details go into a spreadsheet. The donor list is exported from Raiser's Edge. Staff drop both files onto one page on the laptop, which cannot reach the internet. |
| 4 | It looks for a donor ID first. If there is none, the model compares the name and ZIP code with every donor. Ninety-five percent sure, and the check is ready. Anything less goes to a person. |
| 5 | A chatbot is machine learning too, but a generalist. Ours is a specialist, built for one job. One way to protect donors is to mask every name before it goes to a chatbot. Our model needs no masking, because nothing leaves the laptop. It costs nothing per check, and says how sure it is. |
| 6 | And the food bank owns it. No subscription, no AI company changing versions, no special hardware. And it can keep getting better with more data. |
| 7 | Here it is, running on the sample files. Press match. |
| 8 | One hundred twenty checks. Seventy-two are ready to enter, and against the answer key, none was wrong. Forty-eight go to a person, each with a reason. |
| 9 | Problem two: which donors to call. One part-time coordinator, and nine hundred donors. |
| 10 | What goes in: gift history from Raiser's Edge, by donor ID, with no names. A second model scores each donor's chance of not giving again. Times the donor's yearly gift, that is dollars at risk. The food bank's rules remove anyone who should not be contacted. |
| 11 | What comes out: twenty donor IDs a week, each with a reason and an action. Staff look up the names and make the calls. |
| 12 | To test it, we hid last year's gifts. Of the model's top twenty-five picks, twenty-three gave again. |
| 13 | To be clear: all data here is invented, and reading a paper check is not solved yet. |
| 14 | Monday's checks start sorted, and the week's call list is ready. |

# Privacy and your data

## What is stored
Your account (email if you sign up), target profiles, the extracted text of resumes you upload (never the original file), resume review reports, saved roles, and mock interview transcripts and scores. Guests get a temporary account that expires after 14 days.

## AI processing
Resume text, job descriptions and interview audio or text are sent to Google's Gemini API to generate results. This project uses Gemini's free tier, under which Google may use submitted content to improve its products. Do not upload anything you are not comfortable sharing. Voice audio streams directly from your browser to Google and is not recorded by this site; only the transcript is saved.

## Deleting your data
Settings → Delete my data permanently deletes your account and everything linked to it (profiles, resumes, reports, interviews, saved roles) immediately. You can also download everything first with Export my data.

## Where is my data stored?
In a Postgres database hosted by Neon, accessed only by this site's backend on Vercel. Passwords are stored only as salted scrypt hashes; you can also sign in by email link or Google.

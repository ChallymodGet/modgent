# Publishing the extension on the Chrome Web Store

Everything the store asks for is in this folder. The text below is ready to paste, field by field.

| File | What it's for |
|---|---|
| `modgent-extension.zip` | The package to upload. Build it with `cd frontend && npm run store-zip` (not committed). It's the `extension/` folder without tests, and without the `localhost` addresses, so it talks only to https://modgent.vercel.app. |
| `screenshot-1-fill.png`, `screenshot-2-save.png`, `screenshot-3-connect.png` | Store screenshots, 1280×800. |
| `promo-small.png` | Small promo tile, 440×280. |
| `make_images.py` | Remakes the images from the real extension: `python docs/chrome-web-store/make_images.py`. The form in them is made up ("Northwind Labs"), and so is the profile (Ada Lovelace, from `extension/field-cases.json`). |

The store icon is `extension/icons/icon-128.png`.

## Steps

1. **Developer account.** Go to https://chrome.google.com/webstore/devconsole, sign in with the Google account that should own the listing, accept the agreement, and pay the one-time US$5 fee. Set a contact email under **Account** and verify it. The store won't publish without one.
2. **Upload.** Run `npm run store-zip` in `frontend/`. In the console, click **New item** and upload `docs/chrome-web-store/modgent-extension.zip`.
3. **Store listing tab.** Paste the text from [Store listing](#store-listing). Upload the icon, the screenshots and the small promo tile.
4. **Privacy tab.** Paste from [Privacy practices](#privacy-practices).
5. **Distribution tab.** Choose **Unlisted** to start: only people with the link can install it, and it can be made Public later without a new review. Leave all regions on, and the price free.
6. **Submit for review.** Reviews usually take from a few days to a couple of weeks. Extensions with access to many sites get a closer look. Google emails the result.
7. **After it's approved,** tell me the store link. I'll point Profile → Browser extension at it, instead of the zip download.

**Updating it later:** raise `version` in `extension/manifest.json`, run `npm run store-zip` again, and upload the new zip under **Package**. Each update is reviewed again.

**Edge:** Edge installs extensions from the Chrome Web Store once you allow it (a banner offers it). Microsoft's own Edge Add-ons store is free and takes the same zip, at https://partner.microsoft.com/dashboard/microsoftedge, if you'd rather list it there too.

## Store listing

**Name:** ModGent (from the manifest)

**Summary** (from the manifest's description, 105 of 132 characters):
> Fills job applications from your ModGent profile. It never submits: you review the form and click Submit.

**Category:** Workflow & Planning

**Language:** English

**Description:**

```
ModGent fills job applications for you, from the profile you keep at modgent.vercel.app. You stay in charge: it never clicks Submit.

How it works
1. Sign in to ModGent, fill in your profile and upload your CV.
2. In ModGent, go to Profile and click Connect extension.
3. Open a job application and click the ModGent button, then Fill this page.

What it fills
• Your name, email, phone, LinkedIn, portfolio and location
• Your CV, attached to the upload field (if the site doesn't already have one)
• The questions that repeat on every application: work authorisation, sponsorship, years of experience, salary expectations, relocation, how you heard about the job, and more
• Dropdowns, radio buttons and location pickers, not only text boxes
• Answers you've given before: when you answer a new question yourself, click Save my answers, and it's filled in for you next time

Fields it filled are outlined in green, and fields that still need you are outlined in purple, so you can check everything before you submit.

What it never does
• It never submits an application or clicks any button for you.
• It never fills or saves equal-opportunity questions (gender, ethnicity, disability, veteran status and similar).
• It never reads an application page until you click Fill this page, and it doesn't track your browsing.

Works on application forms from Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Pinpoint, Personio, Rippling, Breezy HR and Workday, including when a company embeds them in its own careers page. On other sites, it fills what it can recognise.

You need a ModGent account to use it. The extension holds no data of its own, apart from the key that connects it to your account. Disconnect it from ModGent at any time.
```

## Privacy practices

**Single purpose:**
> Fill in job application forms, when the user asks, with the details and answers saved in their ModGent profile. The user reviews the form and submits it themselves.

**Permission justifications:**

| Permission | Justification |
|---|---|
| `storage` | Stores the connection key that links the extension to the user's ModGent account, and the address of that account. Nothing else is stored. |
| `activeTab` | Fills the application form in the tab the user is looking at, only when they click "Fill this page" or "Save my answers" in the popup. |
| `scripting` | Injects the form-filling script into the current tab, and into its frames, when the user clicks "Fill this page". The script is part of the extension package. |
| Host permissions | `modgent.vercel.app` is the user's ModGent account. The extension reads their profile from it, and a script there receives the connection key when they click Connect extension. The other hosts are applicant-tracking systems (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Pinpoint, Personio, Rippling, Breezy HR, Workday). Companies often embed their application forms in a frame from one of these sites inside their own careers page. activeTab alone covers only the top page, so without these hosts the embedded form couldn't be filled. Nothing runs on these sites until the user clicks Fill this page. |

**Remote code:** No, I am not using remote code. All JavaScript is in the package. The extension fetches only JSON data and the user's own CV from the ModGent API.

**Data usage.** Tick these:
- **Personally identifiable information:** name, email, phone number and location, read from the user's ModGent profile and typed into the form.
- **Website content:** with "Save my answers", the questions on the application form that the user answered themselves, and their answers, are sent to their ModGent account.
- **Web history:** after "Fill this page", the host name of that page (such as jobs.lever.co) and how many fields were filled are sent to the user's ModGent account as a usage count. Not the full address, and no other pages.

Leave the rest unticked. There's no health, financial, authentication or location-tracking data, and no personal messages.

Then tick all three certifications:
- I do not sell or transfer user data to third parties, outside of the approved use cases.
- I do not use or transfer user data for purposes that are unrelated to my item's single purpose.
- I do not use or transfer user data to determine creditworthiness or for lending purposes.

**Privacy policy URL:** https://modgent.vercel.app/privacy.html

The policy covers the extension, under "The browser extension". **Set `PRIVACY_CONTACT` on Vercel before you submit.** Reviewers expect the policy to say how to reach you, and that section stays hidden until the setting is set.

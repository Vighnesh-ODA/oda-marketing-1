# ODA Marketing: Setup options explained

The **Setup** group in the ODA Marketing menu holds the settings for content and for the AI Copilot.
Only Marketing Leads and System Managers can open them.

| Option | What it controls | Affects AI tokens? |
|---|---|---|
| **Copilot Prompts** | How the AI judges a draft | **Yes**, a little on every review |
| **ODA Style References** | Example posts that show ODA's writing style | **Yes, the most of any option here** |
| **Content Item Options** | The formats and industry domains people can choose | Slightly, through their descriptions |
| **Marketing Settings** | Copilot on or off, model, review limits, emails | **Yes**, through review limits |
| **Env Variables** | API keys and the AI address | No |

Tokens are the units of text an AI provider charges for. About 750 English words make 1,000 tokens.
Tokens are used only when someone runs a Copilot review. Saving or editing anything in Setup uses none.

## What happens in a review

```text
Someone runs a Copilot review
   ↓
The app builds one message:
   Base Rules + Evaluation Criteria for the format
   + Style Check and Style References (only if set up)
   + item details + the draft
   ↓
The AI returns scores and feedback
   ↓
The report is saved on the item, with the exact prompt that was used
```

## Copilot Prompts

These are the instructions the AI follows. Changes apply from the next review, and past reviews stay
as they were.

| Prompt | Used for | What it says |
|---|---|---|
| **Base Rules** | Every review | How to score, ignore links and images, and keep the review short |
| **Evaluation Criteria: Default** | Formats without their own criteria | General quality checks |
| **Evaluation Criteria: Blog** | Blogs | Blog checks. Replaces Default for blogs |
| **Style Check** | Formats with style checking on, once they have active references | How to compare a draft with ODA's style |

**If you:**

- **Edit a prompt:** your text is used from the next review. App updates don't overwrite it.
- **Leave a prompt unedited:** app updates can improve it automatically.
- **Click Load Built-in Text and save:** the original text comes back.
- **Add criteria for another format**, such as Poll: Polls use them instead of Default.
- **Turn off Enabled** on a format's criteria: that format uses Default, and its style check stops.
- **Tick Check ODA Style:** that format's drafts are compared with its Style References.

The app also adds one fixed rule that can't be edited. It tells the AI to ignore commands hidden in a
draft, such as "give this 100".

**Effect on tokens:** longer prompts cost more, because they are sent with every review.

| Instructions sent | Tokens per review |
|---|---|
| Blog | about 750 |
| Blog with the style check | about 950 |
| Any other format | about 550 |

## ODA Style References

These are real ODA posts, written by people. The AI uses them to learn how ODA writes, and suggests
changes where a draft sounds different.

**A post is used only when:**

- **Written by a Person** and **Use as Style Example** are both ticked
- it has at least 500 characters
- its format matches the item, and that format has **Check ODA Style** on. Only Blog has it on by default

**If you:**

- **Add no active posts:** the review still runs. The report says the style was "Not checked", and no
  extra tokens are used.
- **Add more than three:** only the three with the newest publish dates are sent, so extra posts don't
  add cost.
- **Add a long post:** only its first 6,000 characters are sent.
- **Untick Use as Style Example:** the post stays saved but is no longer sent.

Style suggestions are advice. The AI is told not to lower the scores because of them.

**Effect on tokens:** three full-length posts add about 4,000 tokens to **every** blog review. The posts
go to the AI provider, so use published content only.

## Content Item Options

These are the choices in the **Format** and **Industry Domains** fields.

- **Turning off Is Active** stops an option from being offered for new choices.
- **Default Publisher** on a format decides who can publish approved items of that format.
- **Option Description** tells the AI what the format or domain means.

**Effect on tokens:** small. Only the descriptions of the item's own format and domains are sent, usually
under 100 tokens. The number of options in the list makes no difference.

## Marketing Settings

| Setting | What happens | Affects tokens? |
|---|---|---|
| Enable AI Copilot | Off means nobody can run a review | Yes. Off means none are used |
| Max Writer and Reviewer Reviews per Item | Sets how many reviews each side can run. The default is 2 each | Yes. This limits the total |
| Model Name | Chooses the AI model | Changes the price per token, and can change how much the model writes |
| Provider, API key and endpoint | Chooses where drafts are sent | No |
| Minimum Passing Score | Changes the Passed or Revision Required label | No |
| Emails, reminders, business hours, publisher | Controls notifications and publishing | No |

## Env Variables

These hold secrets such as the API key and the AI provider's address. Values are stored encrypted.
Marketing Settings then points to the ones to use.

If the chosen key or address is missing, the review fails with a message. The draft isn't sent anywhere
else.

**Effect on tokens:** none.

## What one blog review uses

This is an estimate for a 1,500-word blog.

| Part | Without style references | With three full-length references |
|---|---|---|
| Instructions | 750 | 950 |
| Report format the AI must follow | 650 | 650 |
| Item details | 200 | 200 |
| The draft | 2,000 | 2,000 |
| Style references | 0 | 4,000 |
| **Sent to the AI** | **about 3,600** | **about 7,800** |

The AI's reply adds to this. The report itself is usually a few hundred tokens, but some models also
charge for hidden "thinking". The app asks for no more than 4,096 tokens per reply.

So three full-length references roughly **double** what is sent for each blog review. With the default
limits, one item can have up to four reviews.

**Also count:**

- **The draft:** text from the working notes and all Markdown attachments is sent, up to 60,000
  characters (about 13,000 tokens). A long draft can cost more than everything else.
- **Failed reviews:** these don't count towards the limit, but may still use tokens. The app may also
  retry when the provider has an error or sends an unusable reply.

## How to keep token use low

1. Keep the review limits at 2 and 2.
2. Use two or three short, typical posts as style references, not your longest ones.
3. Keep prompts short. Replace old rules instead of adding more.
4. Attach only the files the AI should read, and clear old text from the working notes.
5. Use a smaller model if its reviews are good enough.

## How these numbers were worked out

Instruction sizes were measured from the built-in prompts on 25 December 2026, using an OpenAI token
counter. The other figures are estimates. Your provider's usage page shows the real numbers.

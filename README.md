# AI Client Portal

**A client portal for a pensions and investments company. Clients see their money, ask for payments and write to the company. An AI model helps staff to see which messages may be urgent.**

![The client's home page, with the pension value, an open request, the costs and what to do](screenshots/home-page.png)

> This is a personal project. The company, Fernhaven Wealth, and its staff and clients are made up. The AI makes mistakes, so a person reads every message. It is not financial or legal advice.

## The problem

Clients call because they can't see things for themselves: what their pension is worth, what it costs, or where their payment is. Staff answer the same questions all day, and a message from someone in real trouble waits in the same queue as all the others.

This portal shows clients the answers on one page. Behind it, staff see what clients wrote, with possible signs of danger at the top.

## What it does

- **Shows everything at a glance:** the value, the costs, how the money is invested, open requests and what the client needs to do.
- **Takes a request for money.** It shows the tax first, asks if someone is pushing the client to move money, and needs a code from the client's phone.
- **Keeps messages, papers and details together.** A new phone number or address waits for a person to check it.
- **Lets a new client apply,** with a photo ID and a proof of address.
- **Looks for urgent messages.** The AI model marks possible danger, a hard time or pressure from a caller. Only staff see the marks.

<img src="how-it-works.png" width="760" alt="Flow chart: a client writes a message, it is saved for a person first, fixed rules and the AI model look for urgent signs, staff see the marked messages at the top, and a person reads and answers every message">

**What a person decides:** every answer, every payment and every change of details. The AI model never writes to a client and never moves money.

**What is switched off:** the AI was also built to answer clients' questions and to fill in forms from a sentence. Both missed their target in the practice runs, so this version doesn't use them. Clients choose from fixed answers or write to a person.

## See it work

**Asking for money**

![The page "My money", with the account, the costs and the form for taking money out](screenshots/my-money.png)

**What staff see**

![The staff page "Questions for us", with the clients' messages and who answers them](screenshots/staff-questions.png)

## Results

These are practice runs with made-up messages. The AI model found 11 of 12 messages about danger and 5 of 6 about a hard time, but none of the 6 about pressure from a caller. It also marked 3 of 12 harmless messages. That is why a person reads every message. The two jobs that are switched off got 32 of 64 questions and 12 of 16 forms right.

## Limitations

- **The AI misses some urgent messages.** It also marks some harmless ones. The marks only change the order of the list.
- **It doesn't answer questions by itself.** A person replies.
- **The other company systems are stand-ins in this copy.** Small programs play the client records and the accounts. They approve and pay a request after about two minutes, and send one fixed practice answer to a question after about six.
- **Codes for the phone appear on a practice page.** No real text message, email or payment is sent.
- **It is a demo on one computer,** not a website for real clients. Its clock starts on 4 January 2027.

## At a glance

| | |
| --- | --- |
| **Type** | Client portal with a staff website, for laptop and phone screens |
| **AI model** | Google's Gemma 4 (`gemma4:e4b`), an open model |
| **What the AI does** | Marks messages that may be urgent, for staff only |
| **Built with** | Python, FastAPI, SQLite and plain web pages |
| **Runs on** | A Windows laptop, with Ollama. No paid service, and no internet after the first download |

## Run it on your own computer

You need Windows, Python 3.13 and [Ollama](https://ollama.com/).

1. Download this repository.
2. Get the AI model: `ollama pull gemma4:e4b`. This is a download of several gigabytes. Without it the portal still works, but no message is marked by the AI.
3. In the folder `App`, run `python -m venv .venv` and then `.venv\Scripts\pip install -r requirements.txt`.
4. Double-click `Start client portal.bat`. The sign-in page opens.
5. Register as a made-up client: client number `FW1009`, date of birth 6 July 1959. The code appears on the page "Practice phone", which is linked there. Choose any password of 12 characters or more, and sign in. Each sign-in needs a new code.

For the staff website, open http://127.0.0.1:8009. On the first visit, one button creates the made-up accounts and shows their passwords once. Sign in as `service`, and open "Questions for us".

## Sources and licence

Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). The full list of sources is in `App/CREDITS.md`. Gemma 4 is used under the Apache 2.0 licence, and is not part of this repository.

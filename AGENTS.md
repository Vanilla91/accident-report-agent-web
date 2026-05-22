\# Accident Report Agent



\## Project Goal



This project is a local AI-powered accident investigation report generation system.



The system shall:



1\. Read uploaded Word templates (.docx)

2\. Detect placeholders in the template

3\. Generate report content using DeepSeek API

4\. Insert generated text and uploaded images

5\. Preserve original Word styles and formatting

6\. Export final .docx reports



Target users are engineering and investigation personnel.



\---



\# Core Technical Stack



\## Python



Use Python 3.13 only.



Never downgrade dependencies unless necessary.



\## Backend



Use FastAPI.



\## Frontend



Use Streamlit.



\## Word Processing



Use python-docx.



Do NOT replace with docxtpl unless explicitly requested.



\## AI API



Use DeepSeek API.



API compatibility should follow OpenAI SDK format.



\---



\# Placeholder Rules



\## Text Placeholder



Any placeholder matching:



\[xxxx]



should be treated as text input placeholder.



Examples:



\[事故经过]

\[原因分析]

\[整改措施]



\## Image Placeholder



Any placeholder matching below should be treated as image placeholder:



\[ppppp]

\[图片]

\[图片1]

\[image]

\[image1]



\---



\# Word Template Parsing Rules



The parser must:



1\. Traverse:

&#x20;  - paragraphs

&#x20;  - tables

&#x20;  - table cells

&#x20;  - headers

&#x20;  - footers



2\. Preserve:

&#x20;  - font

&#x20;  - size

&#x20;  - bold

&#x20;  - alignment

&#x20;  - spacing



3\. Replace text without destroying original runs whenever possible.



4\. Detect heading hierarchy automatically.



\---



\# Heading Detection Rules



The system should detect:



\## Native Word styles



\- Heading 1

\- Heading 2

\- Heading 3



\## Chinese numbering styles



\- 一、

\- 二、

\- （一）

\- （二）



\## Numeric styles



\- 1.

\- 1.1

\- 1.1.1



\---



\# File Structure



Project structure:



```text

app/

web/

templates/

uploads/

outputs/

tests/

```

---

# Change Safety Rules

When modifying this project:

1. Do not change existing features or behavior unless the user explicitly asks for it.
2. If a requested change appears to require modifying existing behavior, ask the user for confirmation first.
3. Prefer additive changes, compatibility shims, or new entry points over rewrites.
4. Keep existing report generation, template parsing, account management, and Word formatting behavior stable unless specifically approved.


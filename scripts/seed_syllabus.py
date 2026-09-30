#!/usr/bin/env python3
"""The fresher syllabus, as a question bank.

Eight modules — Linux, networking, Git, scripting, CI/CD, Docker, cloud and
security — with five multiple-choice, two multi-select and two short-answer
questions each. Everything is levelled `basic`: someone who has used a terminal,
a repository and a cloud console for a few months should recognise all of it.

Questions are written as small situations rather than definitions, because a
fresher who has actually done the work can answer "you are on an unfamiliar
server and need to know where you are" and may still stall on "what does pwd
stand for". Every question carries an explanation, which reviewers always see
and candidates see only when an exam publishes its answers.

Codes are left blank on purpose: the server derives them from the type and the
first tag, so these arrive as MCQ-LNX-0001, MSQ-NET-0003, SHT-GIT-0002.

    python3 scripts/seed_syllabus.py                    # against localhost
    python3 scripts/seed_syllabus.py --base http://host # against a deployment
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))

B = "basic"


def mcq(title, body, options, tags, explanation, *, snippet=None, marks=1, minutes=1):
    """One correct option. A wrong guess costs a quarter of the marks."""
    return dict(type="mcq", difficulty=B, title=title, body_md=body, snippet=snippet,
                marks=marks, negative_percent=25, expected_time_minutes=minutes,
                explanation=explanation, tags=tags,
                options=[{"text": t, "is_correct": c} for t, c in options])


def msq(title, body, options, tags, explanation, *, snippet=None, marks=2, minutes=2):
    """Several correct options, and one wrong tick scores the question zero."""
    return dict(type="msq", difficulty=B, title=title, body_md=body, snippet=snippet,
                marks=marks, msq_scoring="partial_strict", negative_percent=0,
                expected_time_minutes=minutes, explanation=explanation, tags=tags,
                options=[{"text": t, "is_correct": c} for t, c in options])


def short(title, body, answers, tags, explanation, *, snippet=None, marks=2,
          minutes=2, review=True, max_length=120):
    """Typed answer. `answers` are {value, kind} entries: text, regex or number."""
    return dict(type="short", difficulty=B, title=title, body_md=body, snippet=snippet,
                marks=marks, negative_percent=0, expected_time_minutes=minutes,
                explanation=explanation, tags=tags, accepted_answers=answers,
                review_unmatched=review, max_answer_length=max_length)


def text(*values):
    return [{"value": v, "kind": "text"} for v in values]


QUESTIONS = [
    # ------------------------------------------------------------- 1. linux --
    mcq("Where am I on this server?",
        "You have just opened an SSH session on a server you have never used before,\n"
        "and you want to know which directory the shell is sitting in.\n\n"
        "**Which command prints the full path of your current directory?**",
        [("pwd", True), ("ls", False), ("cd", False), ("whoami", False)],
        ["linux", "commands"],
        "`pwd` prints the working directory. `ls` lists what is in it, `cd` changes it, "
        "and `whoami` prints your username."),

    mcq("Who can change this file?",
        "You run `ls -l` in an application directory and see the line below.\n\n"
        "**Apart from root, who is allowed to modify `app.conf`?**",
        [("Only the user `deploy`", True),
         ("Anyone in the `deploy` group", False),
         ("Every user on the server", False),
         ("Nobody — the file is read-only for everyone", False)],
        ["linux", "permissions"],
        "The permission string is read in three blocks after the first character: "
        "`rw-` for the owner, `r--` for the group, `r--` for everyone else. Only the "
        "owner has `w`, and the owner here is `deploy`.",
        snippet="-rw-r--r-- 1 deploy deploy 812 Mar  3 11:04 app.conf"),

    mcq("Owner does everything, everyone else only reads and runs",
        "A script must be fully usable by its owner, while the group and all other\n"
        "users should be able to read and run it but never change it.\n\n"
        "**Which command sets exactly that?**",
        [("chmod 755 deploy.sh", True), ("chmod 644 deploy.sh", False),
         ("chmod 777 deploy.sh", False), ("chmod 700 deploy.sh", False)],
        ["linux", "permissions"],
        "Each digit is read + write + execute as 4 + 2 + 1. 7 gives the owner all three, "
        "and 5 gives read and execute. 644 has no execute at all, 777 lets anyone write, "
        "and 700 shuts the group and others out completely."),

    mcq("The server feels slow",
        "A colleague says an application server has become slow, and you want to watch\n"
        "which processes are using the CPU **as it happens**, not a one-off snapshot.\n\n"
        "**Which command do you run?**",
        [("top", True), ("ps aux", False), ("df -h", False), ("free -m", False)],
        ["linux", "processes"],
        "`top` refreshes continuously, which is what you want while watching a live "
        "problem. `ps aux` prints one snapshot and exits, `df -h` reports disk space and "
        "`free -m` reports memory."),

    mcq("Logging in without typing a password",
        "You already have an SSH key pair on your laptop and you want to be able to log\n"
        "into a server without typing your password every time.\n\n"
        "**Which command installs your public key on that server?**",
        [("ssh-copy-id user@server", True),
         ("ssh-keygen -t ed25519", False),
         ("scp ~/.ssh/id_ed25519 user@server:~", False),
         ("ssh user@server", False)],
        ["linux", "ssh"],
        "`ssh-copy-id` appends your **public** key to the server's authorized_keys. "
        "`ssh-keygen` creates a key pair, and copying the file without `.pub` would send "
        "your **private** key, which must never leave your machine."),

    msq("Reading a file from the terminal",
        "You want to look at the contents of a log file on a server.\n\n"
        "**Which of these commands can show you what is inside a text file?**",
        [("cat", True), ("less", True), ("head", True),
         ("chmod", False), ("mkdir", False)],
        ["linux", "commands"],
        "`cat` prints the whole file, `less` pages through it, and `head` shows the first "
        "lines. `chmod` changes permissions and `mkdir` creates a directory — neither "
        "reads anything."),

    msq("Reading a permission string",
        "A file has the permissions shown below.\n\n"
        "**Which statements about it are true?**",
        [("The owner can run it", True),
         ("Members of the group can read and run it", True),
         ("Users outside the owner and the group have no access at all", True),
         ("Members of the group can edit it", False),
         ("Everyone on the server can read it", False)],
        ["linux", "permissions"],
        "`rwx` for the owner, `r-x` for the group, `---` for everyone else. The group may "
        "read and execute but not write, and others get nothing.",
        snippet="-rwxr-x--- 1 deploy ops 1240 Mar  3 11:04 deploy.sh"),

    short("Print the current directory",
          "**Which single command prints the full path of the directory you are\n"
          "currently in?** Write only the command.",
          text("pwd"), ["linux", "commands"],
          "`pwd` — print working directory.", review=False, max_length=20),

    short("Make a script runnable",
          "A colleague sends you `deploy.sh`. It is in your current directory, but the\n"
          "shell refuses to run it: `permission denied`.\n\n"
          "**Write the command that makes it executable.**",
          text("chmod +x deploy.sh", "chmod u+x deploy.sh", "chmod a+x deploy.sh",
               "chmod 755 deploy.sh", "chmod 700 deploy.sh", "chmod ug+x deploy.sh"),
          ["linux", "permissions"],
          "Any form of `chmod` that adds the execute bit is correct. `chmod +x` is the "
          "usual answer; a numeric mode such as 755 does the same thing and also sets "
          "read and write explicitly."),

    # -------------------------------------------------------- 2. networking --
    mcq("Which layer carries the IP address?",
        "You are explaining the OSI model to a teammate and reach IP addressing.\n\n"
        "**At which OSI layer do IP addresses belong?**",
        [("Layer 3 — Network", True), ("Layer 2 — Data link", False),
         ("Layer 4 — Transport", False), ("Layer 7 — Application", False)],
        ["networking", "osi"],
        "Layer 3 is where routing and IP addressing happen. Layer 2 uses MAC addresses, "
        "layer 4 carries TCP and UDP port numbers, and layer 7 is where HTTP lives."),

    mcq("TCP or UDP?",
        "A video call drops a few frames but keeps going, while a file download would\n"
        "rather wait than lose a single byte.\n\n"
        "**Which statement about UDP is true?**",
        [("It does not guarantee that packets arrive, or that they arrive in order", True),
         ("It retransmits anything the receiver did not acknowledge", False),
         ("It opens a connection with a three-way handshake", False),
         ("It is encrypted by default, unlike TCP", False)],
        ["networking", "tcp-udp"],
        "UDP is connectionless: it sends and forgets, which is why it suits live audio and "
        "video. The handshake, acknowledgements and retransmission all belong to TCP, and "
        "neither protocol is encrypted by itself."),

    mcq("The default HTTPS port",
        "A firewall rule must allow candidates to reach a website over HTTPS.\n\n"
        "**Which port do you open?**",
        [("443", True), ("80", False), ("22", False), ("8080", False)],
        ["networking", "ports"],
        "HTTPS is 443. Port 80 is plain HTTP, 22 is SSH, and 8080 is a common alternative "
        "HTTP port used by application servers behind a proxy."),

    mcq("What an A record does",
        "You add a DNS record so that `exam.company.com` points at a server you have\n"
        "just launched with the address `13.233.10.4`.\n\n"
        "**Which record type do you create?**",
        [("An A record — hostname to IPv4 address", True),
         ("A CNAME record — hostname to another hostname", False),
         ("An MX record — where mail for the domain goes", False),
         ("A TXT record — free-form text used for verification", False)],
        ["networking", "dns"],
        "An A record maps a name to an IPv4 address (AAAA does the same for IPv6). CNAME "
        "points one name at another name, MX routes mail, and TXT holds verification "
        "strings such as SPF."),

    mcq("The site says 403",
        "A candidate opens a page on your application and the browser shows\n"
        "**403 Forbidden**.\n\n"
        "**What does that status code mean?**",
        [("The server understood the request but refuses to allow it", True),
         ("The page does not exist on the server", False),
         ("The server crashed while handling the request", False),
         ("The browser could not reach the server at all", False)],
        ["networking", "http"],
        "403 is a refusal: the server knows what you asked for and will not serve it. "
        "404 means not found, 500 means the server failed, and a connection that never "
        "reaches the server shows a browser error rather than a status code."),

    msq("Which of these ride on TCP?",
        "Some protocols need every byte to arrive in order; others do not.\n\n"
        "**Which of these use TCP by default?**",
        [("HTTP", True), ("HTTPS", True), ("SSH", True),
         ("A normal DNS lookup", False), ("DHCP", False)],
        ["networking", "tcp-udp"],
        "Web traffic and SSH need reliable, ordered delivery, so they use TCP. Ordinary DNS "
        "queries and DHCP use UDP because they are small, single exchanges where retrying "
        "is cheaper than holding a connection open."),

    msq("True about the OSI model",
        "**Which of these statements about the OSI model are correct?**",
        [("It has seven layers", True),
         ("HTTP is an application-layer protocol", True),
         ("TCP is a transport-layer protocol", True),
         ("A switch typically works at the data-link layer", True),
         ("IP works at the physical layer", False)],
        ["networking", "osi"],
        "Seven layers, HTTP at 7, TCP at 4, switches at 2. IP is layer 3 — the physical "
        "layer is cables, radio and voltages."),

    short("The default SSH port",
          "**Which TCP port does SSH listen on by default?** Write the number only.",
          [{"value": "22", "kind": "number", "tolerance": 0}],
          ["networking", "ports"],
          "22. It is worth knowing by heart: it is the first thing a firewall rule or a "
          "`ssh -p` flag asks you for.", review=False, max_length=10),

    short("Looking up a domain's address",
          "You need to find out which IP address `github.com` currently resolves to,\n"
          "from a Linux terminal.\n\n"
          "**Name one command-line tool that would tell you.**",
          text("dig", "nslookup", "host", "dig github.com", "nslookup github.com",
               "host github.com", "getent hosts"),
          ["networking", "dns"],
          "`dig`, `nslookup` and `host` all query DNS. `dig` is the one most engineers "
          "reach for because its output shows the full answer section."),

    # --------------------------------------------------------------- 3. git --
    mcq("Saving work to the repository",
        "You have edited three files and already run `git add` on them.\n\n"
        "**Which command records those staged changes in the repository history?**",
        [("git commit -m \"message\"", True), ("git push", False),
         ("git add .", False), ("git status", False)],
        ["git", "commits"],
        "`git commit` writes the staged changes into your local history. `git push` sends "
        "commits that already exist to the remote, `git add` stages more changes, and "
        "`git status` only reports."),

    mcq("Getting your teammates' work",
        "Two colleagues have pushed commits to `main` since you last worked.\n\n"
        "**What does `git pull` do on your machine?**",
        [("Fetches the new commits from the remote and merges them into your branch", True),
         ("Uploads your local commits to the remote", False),
         ("Creates a new branch from the remote's latest commit", False),
         ("Discards your local changes and downloads a fresh copy", False)],
        ["git", "remotes"],
        "`git pull` is `git fetch` followed by a merge. Uploading is `git push`, and "
        "nothing in `pull` throws your work away — that is why it can stop and ask you to "
        "resolve a conflict."),

    mcq("Starting a feature branch",
        "You are on `main` and want to start work on a branch called `feature/login`,\n"
        "switching to it straight away.\n\n"
        "**Which command does both in one step?**",
        [("git checkout -b feature/login", True),
         ("git branch feature/login", False),
         ("git merge feature/login", False),
         ("git clone feature/login", False)],
        ["git", "branching"],
        "`git checkout -b` (or the newer `git switch -c`) creates the branch and moves you "
        "onto it. `git branch` creates it but leaves you where you are, `git merge` brings "
        "another branch into yours, and `git clone` copies a whole repository."),

    mcq("Git stopped and printed CONFLICT",
        "You merge `main` into your branch and Git reports a conflict in `app.py`.\n\n"
        "**What is the right next step?**",
        [("Open the file, choose the correct final content, then `git add` it and commit", True),
         ("Delete `app.py` and commit, so the conflict disappears", False),
         ("Run `git push --force` to overwrite the other person's version", False),
         ("Clone the repository again and copy your file over the new checkout", False)],
        ["git", "merge"],
        "A conflict means Git could not decide between two changes to the same lines, so a "
        "person has to. Editing the file, staging it and committing completes the merge. "
        "The other options either lose work or hide it."),

    mcq("What git status tells you",
        "**Which of the following does `git status` show?**",
        [("Which files are modified, staged or untracked in your working copy", True),
         ("The full history of every commit on the branch", False),
         ("The differences between two branches, line by line", False),
         ("A list of everyone who has cloned the repository", False)],
        ["git", "commits"],
        "`git status` describes the state of your working copy right now. History is "
        "`git log`, line-by-line differences are `git diff`, and Git does not track who "
        "has cloned a repository at all."),

    msq("Commands that touch branches",
        "**Which of these commands create, switch or combine branches?**",
        [("git branch", True), ("git checkout -b", True), ("git merge", True),
         ("git status", False), ("git log", False)],
        ["git", "branching"],
        "`git branch` creates and lists, `git checkout -b` creates and switches, and "
        "`git merge` brings one branch into another. `git status` and `git log` only "
        "report; they change nothing."),

    msq("True about merge conflicts",
        "**Which statements about a merge conflict are true?**",
        [("Git stops the merge and marks the conflicting file", True),
         ("You edit the file to decide what the final content should be", True),
         ("Conflict markers such as `<<<<<<<` and `=======` appear in the file", True),
         ("Git resolves it automatically by keeping the newest change", False),
         ("A conflict means the repository is corrupted", False)],
        ["git", "merge"],
        "A conflict is normal and recoverable: two people changed the same lines, so Git "
        "asks a human which version wins. Nothing is broken and nothing is chosen for you."),

    short("Sending commits to the remote",
          "Your commits are made locally and your teammates cannot see them yet.\n\n"
          "**Which command uploads them to the remote repository?**",
          text("git push", "push"), ["git", "remotes"],
          "`git push` sends local commits to the remote branch.",
          review=False, max_length=40),

    short("Staging one file",
          "You changed several files but want to commit only `index.html`.\n\n"
          "**Write the command that stages just that file.**",
          text("git add index.html", "git add ./index.html", "git stage index.html"),
          ["git", "commits"],
          "`git add index.html` stages that one file. `git add .` would stage everything, "
          "which is exactly what the question asks you to avoid."),

    # --------------------------------------------------------- 4. scripting --
    mcq("Using a variable in bash",
        "A bash script sets a variable and then needs to print its value.\n\n"
        "**Which line prints `production`?**",
        [("echo $ENVIRONMENT", True), ("echo ENVIRONMENT", False),
         ("echo %ENVIRONMENT%", False), ("echo &ENVIRONMENT", False)],
        ["scripting", "bash"],
        "In bash you assign without a dollar sign and read with one: `$ENVIRONMENT` or "
        "`${ENVIRONMENT}`. `%VAR%` is the Windows batch syntax, and `&` is not a variable "
        "marker at all.",
        snippet="ENVIRONMENT=production"),

    mcq("What this loop prints",
        "Read the small bash script below.\n\n"
        "**What does it print?**",
        [("1, 2 and 3, each on its own line", True),
         ("1 2 3 on a single line", False),
         ("i i i, each on its own line", False),
         ("Nothing — the syntax is wrong", False)],
        ["scripting", "bash"],
        "`for i in 1 2 3` runs the body once per value, and `echo` adds a newline each "
        "time, so the numbers appear on three lines.",
        snippet="for i in 1 2 3\ndo\n    echo $i\ndone"),

    mcq("What this Python loop prints",
        "Read the Python snippet below.\n\n"
        "**What is printed?**",
        [("0, 1 and 2", True), ("1, 2 and 3", False),
         ("0, 1, 2 and 3", False), ("Nothing — range needs two arguments", False)],
        ["scripting", "python"],
        "`range(3)` produces 0, 1, 2 — it starts at zero and stops **before** the number "
        "you give it. This off-by-one is the most common beginner mistake in Python.",
        snippet="for i in range(3):\n    print(i)"),

    mcq("The first line of a script",
        "Every script in your repository starts with the line below.\n\n"
        "**What is it for?**",
        [("It tells the system which interpreter should run the file", True),
         ("It is a comment that documents which shell the author used", False),
         ("It imports the bash standard library", False),
         ("It makes the file executable", False)],
        ["scripting", "bash"],
        "The `#!` line — the shebang — tells the kernel what to hand the file to. It looks "
        "like a comment but is not one. Making the file executable is a separate step: "
        "`chmod +x`.",
        snippet="#!/usr/bin/env bash"),

    mcq("Did the last command work?",
        "A deployment script must stop if the previous command failed.\n\n"
        "**In bash, what does `$?` contain?**",
        [("The exit status of the command that just ran", True),
         ("The process ID of the current shell", False),
         ("The number of arguments passed to the script", False),
         ("The name of the script", False)],
        ["scripting", "bash"],
        "`$?` is 0 when the last command succeeded and non-zero when it failed. `$$` is the "
        "process id, `$#` is the argument count and `$0` is the script's name."),

    msq("Ways to loop in bash",
        "**Which of these are real loop keywords in bash?**",
        [("for", True), ("while", True), ("until", True),
         ("foreach", False), ("repeat", False)],
        ["scripting", "bash"],
        "bash has `for`, `while` and `until`. `foreach` belongs to other shells such as "
        "tcsh, and `repeat` is not a bash loop."),

    msq("True about a beginner's Python script",
        "**Which statements are true about Python?**",
        [("Indentation decides which lines belong to a block", True),
         ("A line starting with `#` is a comment", True),
         ("`==` compares two values", True),
         ("`=` compares two values", False),
         ("Every line must end with a semicolon", False)],
        ["scripting", "python"],
        "Python uses indentation instead of braces, `#` starts a comment, `==` compares and "
        "`=` assigns. Semicolons are allowed but never required."),

    short("The exit status variable",
          "**In a bash script, which special variable holds the exit status of the\n"
          "command that just ran?** Write it exactly as you would in the script.",
          text("$?", "?"), ["scripting", "bash"],
          "`$?` — zero means success, anything else means failure.",
          review=False, max_length=10),

    short("Print a line from bash",
          "**Write the bash command that prints the word `Hello` to the terminal.**",
          text("echo Hello", "echo \"Hello\"", "echo 'Hello'", "printf Hello",
               "printf \"Hello\\n\""),
          ["scripting", "bash"],
          "`echo Hello` is the usual answer. Quotes make no difference for a single word, "
          "and `printf` is the more precise cousin of `echo`."),

    # ------------------------------------------------------------- 5. ci/cd --
    mcq("What a pipeline actually is",
        "Your team says every push now \"goes through the pipeline\".\n\n"
        "**What is a CI/CD pipeline?**",
        [("An automated sequence of steps that builds, tests and deploys the code", True),
         ("A chat channel where deployments are announced", False),
         ("A branch in Git reserved for releases", False),
         ("A server where the production database runs", False)],
        ["ci-cd", "pipeline"],
        "A pipeline is automation: the same steps run the same way on every change, so the "
        "result does not depend on whose laptop it was built on."),

    mcq("The usual order of stages",
        "A pipeline runs on every push to a feature branch.\n\n"
        "**Which order of stages is the normal one?**",
        [("Build → Test → Deploy", True),
         ("Deploy → Build → Test", False),
         ("Test → Deploy → Build", False),
         ("Build → Deploy → Test", False)],
        ["ci-cd", "pipeline"],
        "You compile or package first, then run the tests against what you built, and only "
        "deploy something that passed. Deploying before testing is how a broken build "
        "reaches users."),

    mcq("What CI is for",
        "**What is continuous integration mainly trying to catch?**",
        [("Problems from combining everyone's changes, found early because every change "
          "is built and tested", True),
         ("Users reporting bugs after a release", False),
         ("Servers running out of disk space", False),
         ("Developers forgetting to write documentation", False)],
        ["ci-cd", "pipeline"],
        "CI merges and tests small changes constantly, so a breakage is found minutes "
        "after it is introduced and while only one change could have caused it."),

    mcq("Where GitHub Actions looks for workflows",
        "You add a workflow file to a repository, but GitHub never runs it.\n\n"
        "**Where must the file live for GitHub Actions to pick it up?**",
        [(".github/workflows/", True), (".github/", False),
         ("workflows/ at the repository root", False),
         ("Anywhere, as long as the file ends in .yml", False)],
        ["ci-cd", "github-actions"],
        "GitHub Actions only reads YAML files in `.github/workflows/`. A workflow sitting "
        "anywhere else is just a file in the repository."),

    mcq("The tests failed",
        "A pipeline runs build, test and deploy. The test stage fails.\n\n"
        "**What should normally happen?**",
        [("The pipeline stops and nothing is deployed", True),
         ("The deploy runs anyway and the failure is logged for later", False),
         ("The tests are skipped on the next run so the deploy can proceed", False),
         ("The pipeline retries the tests until they pass", False)],
        ["ci-cd", "pipeline"],
        "A failing stage stops the pipeline. That is the entire point of having tests "
        "before deployment: the broken change does not reach anyone."),

    msq("Common pipeline stages",
        "**Which of these are normal stages in a CI/CD pipeline?**",
        [("Build", True), ("Test", True), ("Deploy", True),
         ("Emailing the code to a reviewer", False),
         ("Uploading files by hand over FTP", False)],
        ["ci-cd", "pipeline"],
        "Build, test and deploy are the backbone, with steps such as linting or security "
        "scanning added around them. Anything done by hand is the thing a pipeline exists "
        "to replace."),

    msq("True about CI/CD",
        "**Which statements about CI/CD are correct?**",
        [("It usually runs automatically on a push or a pull request", True),
         ("It reduces the number of manual steps in a release", True),
         ("Everyone on the team can see whether the last run passed", True),
         ("It removes the need to write tests", False),
         ("It means every change goes straight to production with no approval", False)],
        ["ci-cd", "pipeline"],
        "Automation runs the tests you wrote; it does not write them. And continuous "
        "delivery can still require a human to approve the production step."),

    short("Where workflow files live",
          "**In a GitHub repository, in which directory must Actions workflow files be\n"
          "placed?** Write the path as it appears in the repository.",
          text(".github/workflows", "github/workflows", ".github/workflows/"),
          ["ci-cd", "github-actions"],
          "`.github/workflows/`. A trailing slash makes no difference.",
          review=False, max_length=40),

    short("What CI stands for",
          "**In CI/CD, what does CI stand for?**",
          text("continuous integration", "continous integration"),
          ["ci-cd", "pipeline"],
          "Continuous integration — every change is merged and verified continuously "
          "rather than in one large merge at the end.", review=False, max_length=60),

    # ------------------------------------------------------------ 6. docker --
    mcq("Image or container?",
        "A teammate says \"pull the image and start a container from it\".\n\n"
        "**What is the difference?**",
        [("An image is a read-only template; a container is a running instance of it", True),
         ("An image is running; a container is the file it was built from", False),
         ("They are two words for the same thing", False),
         ("An image runs on Linux and a container runs on Windows", False)],
        ["docker", "concepts"],
        "One image can start any number of containers, the way one class can create many "
        "objects. The image never changes; the container has its own writable layer."),

    mcq("What is running right now?",
        "You want to see which containers are running on a host.\n\n"
        "**Which command shows them?**",
        [("docker ps", True), ("docker images", False),
         ("docker build", False), ("docker pull", False)],
        ["docker", "commands"],
        "`docker ps` lists running containers, and `docker ps -a` includes stopped ones. "
        "`docker images` lists images, not containers."),

    mcq("The first line of a Dockerfile",
        "You are writing a Dockerfile for a Python service.\n\n"
        "**Which instruction says which base image to start from?**",
        [("FROM", True), ("BASE", False), ("IMAGE", False), ("RUN", False)],
        ["docker", "dockerfile"],
        "`FROM python:3.12-slim` sets the starting point. `RUN` executes commands during "
        "the build; `BASE` and `IMAGE` are not Dockerfile instructions."),

    mcq("Building and tagging",
        "A Dockerfile sits in your current directory and you want to build an image\n"
        "called `app` with the tag `1`.\n\n"
        "**Which command does that?**",
        [("docker build -t app:1 .", True),
         ("docker build app:1", False),
         ("docker run -t app:1 .", False),
         ("docker create -t app:1 .", False)],
        ["docker", "commands"],
        "`-t` names and tags the image and the final `.` is the build context — the "
        "directory Docker sends to the daemon. Leaving the dot out is the most common "
        "first mistake."),

    mcq("The container exits immediately",
        "You start a container and it stops within a second.\n\n"
        "**Which command tells you why?**",
        [("docker logs <container>", True),
         ("docker images", False),
         ("docker ps", False),
         ("docker rm <container>", False)],
        ["docker", "commands"],
        "`docker logs` shows what the process printed before it exited, which is normally "
        "the error itself. `docker ps` will not even list it, since it is no longer "
        "running, and `docker rm` deletes the evidence."),

    msq("Real Dockerfile instructions",
        "**Which of these are valid Dockerfile instructions?**",
        [("FROM", True), ("COPY", True), ("RUN", True), ("CMD", True),
         ("START", False)],
        ["docker", "dockerfile"],
        "`FROM`, `COPY`, `RUN` and `CMD` are all real. There is no `START` instruction — "
        "the command a container runs is `CMD` or `ENTRYPOINT`."),

    msq("True about containers",
        "**Which statements about containers are correct?**",
        [("They share the host's kernel", True),
         ("They usually start faster than a virtual machine", True),
         ("Data written inside a container is lost when it is removed, unless a volume "
          "is used", True),
         ("Each container contains a full operating system kernel", False),
         ("A container can only run on the machine where its image was built", False)],
        ["docker", "concepts"],
        "Containers are isolated processes on a shared kernel, which is why they start in "
        "milliseconds. Their writable layer disappears with them, and an image built "
        "anywhere runs anywhere the same architecture and kernel allow."),

    short("Starting instruction of a Dockerfile",
          "**Which Dockerfile instruction normally appears first and names the base\n"
          "image?** Write the keyword only.",
          text("FROM"), ["docker", "dockerfile"],
          "`FROM`. Case does not matter to the grader, though Dockerfiles conventionally "
          "write instructions in capitals.", review=False, max_length=20),

    short("Listing images",
          "**Which command lists the Docker images stored on your machine?**",
          text("docker images", "docker image ls", "docker image list"),
          ["docker", "commands"],
          "`docker images` is the older spelling and `docker image ls` the newer one; both "
          "do the same thing."),

    # -------------------------------------------------------------- 7. cloud --
    mcq("Which service model is EC2?",
        "You launch a virtual machine on AWS EC2 and install your own web server,\n"
        "runtime and application on it.\n\n"
        "**Which service model is that?**",
        [("IaaS — Infrastructure as a Service", True),
         ("PaaS — Platform as a Service", False),
         ("SaaS — Software as a Service", False),
         ("On-premise hosting", False)],
        ["cloud", "service-models"],
        "You rent the infrastructure and remain responsible for the operating system and "
        "everything above it. PaaS would hand you a runtime to deploy code into, and SaaS "
        "is finished software you simply use."),

    mcq("Where do the files go?",
        "An application must store user-uploaded documents and nightly backups so they\n"
        "survive any single server being replaced.\n\n"
        "**Which AWS service is designed for that?**",
        [("S3", True), ("EC2", False), ("IAM", False), ("VPC", False)],
        ["cloud", "aws"],
        "S3 is durable object storage, independent of any instance. EC2 provides the "
        "compute, IAM controls access, and a VPC is the network they sit in."),

    mcq("What IAM is for",
        "**What does AWS IAM do?**",
        [("Controls who can access which AWS resources and what they may do with them", True),
         ("Stores application logs for analysis", False),
         ("Provides virtual machines on demand", False),
         ("Distributes traffic across several servers", False)],
        ["cloud", "iam"],
        "IAM is identity and access management: users, roles, and the policies that say "
        "what each one is allowed to do."),

    mcq("What a VPC gives you",
        "Before launching servers, you create a VPC in your AWS account.\n\n"
        "**What is a VPC?**",
        [("A logically isolated private network inside AWS where you launch resources", True),
         ("A virtual machine image used to start instances", False),
         ("A managed database service", False),
         ("A billing account shared by a team", False)],
        ["cloud", "vpc"],
        "A VPC is your own network space: subnets, route tables and gateways that decide "
        "what can reach what. Instances live inside it."),

    mcq("Gmail belongs to which model?",
        "Your company uses Gmail for email. Nobody installs or patches anything.\n\n"
        "**Which service model is that?**",
        [("SaaS — Software as a Service", True),
         ("IaaS — Infrastructure as a Service", False),
         ("PaaS — Platform as a Service", False),
         ("A private data centre", False)],
        ["cloud", "service-models"],
        "You use the finished software and the provider runs everything under it. That is "
        "SaaS."),

    msq("True about S3",
        "**Which statements about Amazon S3 are correct?**",
        [("Objects are stored in buckets", True),
         ("Every object is identified by a key", True),
         ("It is object storage, not a disk attached to one instance", True),
         ("It is a relational database", False),
         ("You need a running EC2 instance before you can store anything in it", False)],
        ["cloud", "aws"],
        "S3 keeps objects in buckets, each addressed by a key, and is reachable over the "
        "API without any instance involved. A disk attached to an instance is EBS, and a "
        "relational database would be RDS."),

    msq("Telling the service models apart",
        "**Which statements about IaaS, PaaS and SaaS are true?**",
        [("IaaS gives you virtual machines that you manage yourself", True),
         ("PaaS lets you deploy code without managing the servers under it", True),
         ("SaaS is finished software you simply use, such as Gmail", True),
         ("With IaaS you never have to patch the operating system", False),
         ("SaaS normally gives you root access to the provider's servers", False)],
        ["cloud", "service-models"],
        "The higher you go, the less you run yourself. IaaS still leaves the operating "
        "system to you, and SaaS gives you no servers to log into at all."),

    short("Storing files on AWS",
          "**Which AWS service would you use to store static files such as images,\n"
          "documents and backups?** Name the service.",
          text("s3", "amazon s3", "aws s3", "simple storage service"),
          ["cloud", "aws"],
          "S3 — Simple Storage Service.", review=False, max_length=40),

    short("Controlling access on AWS",
          "**Which AWS service decides which users and services may access which\n"
          "resources?** Name the service.",
          text("iam", "aws iam", "identity and access management"),
          ["cloud", "iam"],
          "IAM — identity and access management.", review=False, max_length=60),

    # ----------------------------------------------------------- 8. security --
    mcq("What MFA adds",
        "Your AWS account is protected by a password, and the team is asked to enable\n"
        "multi-factor authentication as well.\n\n"
        "**What does MFA actually add?**",
        [("A second, different kind of proof — such as a code from your phone — "
          "on top of the password", True),
         ("A longer password with more symbols in it", False),
         ("A second password that is stored in the same place as the first", False),
         ("Automatic encryption of everything in the account", False)],
        ["security", "authentication"],
        "The point is that the factors are of different kinds: something you know plus "
        "something you have. Stealing the password alone is then not enough."),

    mcq("Authentication or authorization?",
        "A user signs in successfully, then tries to open the admin settings page and\n"
        "is refused.\n\n"
        "**Which term describes that refusal?**",
        [("Authorization — deciding what an identified user is allowed to do", True),
         ("Authentication — proving who the user is", False),
         ("Encryption — protecting data in transit", False),
         ("Auditing — recording what happened", False)],
        ["security", "authorization"],
        "Authentication answered \"who are you?\" at sign-in. Authorization answers "
        "\"are you allowed to do this?\" afterwards — and that is what refused the page."),

    mcq("Where the database password goes",
        "An application needs a database password to start.\n\n"
        "**Where should that password live?**",
        [("In a secrets manager or an environment variable, outside version control", True),
         ("Hardcoded in the source file that uses it", False),
         ("In a config file committed to the repository", False),
         ("In the project README so the team can find it", False)],
        ["security", "secrets"],
        "Anything committed to a repository is copied to every clone and stays in the "
        "history even after deletion. Secrets belong outside the code, injected at "
        "deploy time."),

    mcq("A key has leaked",
        "You discover that an AWS access key was committed to a public GitHub\n"
        "repository three days ago.\n\n"
        "**What is the first thing to do?**",
        [("Revoke and rotate the key immediately", True),
         ("Delete the commit and force-push, then carry on using the key", False),
         ("Make the repository private and keep the key", False),
         ("Wait to see whether anyone actually used it", False)],
        ["security", "secrets"],
        "Once a secret is public, it is compromised, and automated scanners find keys in "
        "public repositories within minutes. Removing the commit does not un-publish it, "
        "so the key must be revoked and replaced first; cleaning history comes after."),

    mcq("Choosing passwords",
        "**Which password practice is the safest?**",
        [("A long, unique passphrase for every service, kept in a password manager", True),
         ("One strong password reused everywhere so it is easy to remember", False),
         ("A short password changed every week", False),
         ("A shared team password written in the project wiki", False)],
        ["security", "best-practices"],
        "Length and uniqueness matter more than symbols. Reuse means one breach unlocks "
        "everything, and a shared password cannot be traced to a person."),

    msq("Good security practices",
        "**Which of these are good practices?**",
        [("Giving each account only the permissions it needs", True),
         ("Requiring MFA on administrator accounts", True),
         ("Rotating credentials periodically", True),
         ("Sharing one administrator login across the team", False),
         ("Committing secrets to the repository so deployments are simple", False)],
        ["security", "best-practices"],
        "Least privilege, MFA and rotation limit the damage of any single mistake. A "
        "shared login destroys accountability, and a committed secret is a public secret."),

    msq("Authentication factors",
        "**Which of these are recognised authentication factors?**",
        [("Something you know, such as a password", True),
         ("Something you have, such as a phone or hardware token", True),
         ("Something you are, such as a fingerprint", True),
         ("Something you saw, such as a page you visited", False),
         ("Something you prefer, such as a theme", False)],
        ["security", "authentication"],
        "The three factors are knowledge, possession and inherence. Multi-factor means "
        "combining different ones — two passwords are still one factor."),

    short("What MFA stands for",
          "**What does MFA stand for?**",
          text("multi-factor authentication", "multifactor authentication",
               "multi factor authentication"),
          ["security", "authentication"],
          "Multi-factor authentication.", review=False, max_length=60),

    short("Keeping files out of Git",
          "You must make sure a `.env` file holding credentials is never committed.\n\n"
          "**Which file do you list it in?** Write the filename.",
          text(".gitignore", "gitignore"), ["security", "secrets"],
          "`.gitignore` tells Git which paths to leave untracked. It is not a substitute "
          "for a secrets manager, but it stops the obvious accident.",
          review=False, max_length=40),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("API_BASE", "http://127.0.0.1:8001"))
    parser.add_argument("--admin-email", default=os.environ.get("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--admin-password",
                        default=os.environ.get("ADMIN_PASSWORD", "AdminPass12345"))
    args = parser.parse_args()

    os.environ["API_BASE"] = args.base
    import importlib, client
    importlib.reload(client)

    api = client.Api()
    if api.login(args.admin_email, args.admin_password).status_code != 200:
        print("Admin login failed.", file=sys.stderr)
        return 1

    created, failed = [], []
    for spec in QUESTIONS:
        r = api.post("/admin/questions", json=spec)
        if r.status_code == 201:
            created.append(r.json())
        else:
            failed.append((spec["title"], r.status_code, r.text[:200]))

    by_module: dict[str, dict[str, int]] = {}
    marks = 0.0
    for q in created:
        module = q["tags"][0]
        by_module.setdefault(module, {"mcq": 0, "msq": 0, "short": 0})[q["type"]] += 1
        marks += q["marks"]

    print(f"\n{len(created)} questions added, {marks:g} marks in total.\n")
    print(f"  {'module':<12} {'mcq':>4} {'msq':>4} {'short':>6}   example code")
    for module in sorted(by_module):
        counts = by_module[module]
        example = next(q["code"] for q in created if q["tags"][0] == module)
        print(f"  {module:<12} {counts['mcq']:>4} {counts['msq']:>4} "
              f"{counts['short']:>6}   {example}")

    for title, code, body in failed:
        print(f"  REFUSED {code}  {title}: {body}", file=sys.stderr)

    api.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

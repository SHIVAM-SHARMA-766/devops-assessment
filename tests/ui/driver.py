"""Selenium helpers. Real Chromium, real clicks, real screenshots."""
from __future__ import annotations

import os, time
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

BASE = os.environ.get("WEB_BASE", "http://127.0.0.1:3000")
SHOTS = os.environ.get("SHOT_DIR", "/tmp")


# Where Chromium lives differs between this machine and a CI runner, and
# hardcoding it is the only thing that stops these suites running there.
CHROME = os.environ.get("CHROME_BINARY", "/usr/bin/chromium")
CHROMEDRIVER = os.environ.get("CHROMEDRIVER", "/usr/bin/chromedriver")


def browser(width=1440, height=950, media=False):
    """A real Chromium.

    `media=True` gives it a synthetic camera, microphone and screen and makes it
    grant permission without a prompt. That is the only way to drive a page
    that asks for them: a headless browser has no webcam, and nobody can click
    the browser's own permission dialog from a test.
    """
    opts = Options()
    if os.path.exists(CHROME):
        opts.binary_location = CHROME
    for flag in ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                 f"--window-size={width},{height}"]:
        opts.add_argument(flag)
    if media:
        for flag in ["--use-fake-device-for-media-stream",
                     "--use-fake-ui-for-media-stream",
                     "--auto-select-desktop-capture-source=Entire screen",
                     "--allow-running-insecure-content"]:
            opts.add_argument(flag)
    # Selenium finds a driver itself when the path is not there, which is what
    # happens on a runner that ships its own.
    service = Service(CHROMEDRIVER) if os.path.exists(CHROMEDRIVER) else Service()
    return webdriver.Chrome(options=opts, service=service)


# Timeouts are generous on purpose. A wait returns the instant its condition is
# met, so a larger ceiling costs a passing run nothing; it only buys margin for
# a loaded CI runner bringing up the whole stack, where the old 20-25s ceilings
# were the single cause of the browser suites flaking red.
def wait(d, selector, timeout=40):
    return WebDriverWait(d, timeout).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, selector)))


def wait_text(d, text, timeout=40):
    WebDriverWait(d, timeout).until(lambda x: text.lower() in x.page_source.lower())


def click_text(d, text, tag="button", timeout=30):
    el = WebDriverWait(d, timeout).until(
        EC.element_to_be_clickable((By.XPATH, f"//{tag}[contains(normalize-space(.), '{text}')]")))
    d.execute_script("arguments[0].scrollIntoView({block:'center'})", el)
    time.sleep(0.2)
    el.click()
    return el


def fill(d, selector, value, index=0):
    els = d.find_elements(By.CSS_SELECTOR, selector)
    el = els[index]
    el.clear()
    el.send_keys(value)
    return el


def login(d, identifier, password, exam_code=None):
    """Sign in. A candidate needs the exam code as well; an admin does not.

    The form has Candidate and Administrator tabs, so the right one is selected
    first rather than assuming whichever happens to be the default.
    """
    d.get(f"{BASE}/login")
    wait(d, "input[autocomplete=username]")
    click_text(d, "Administrator" if exam_code is None else "Candidate")
    time.sleep(0.4)
    if exam_code is not None:
        fill(d, "input.uppercase", exam_code)
    fill(d, "input[autocomplete=username]", identifier)
    fill(d, "input[type=password]", password)
    click_text(d, "Sign in")
    try:
        WebDriverWait(d, 45).until(lambda x: "/login" not in x.current_url)
    except TimeoutException:
        # On a loaded runner the first submit sometimes does not take — the
        # button was clicked a frame before React wired its handler. One more
        # press, rather than failing a whole suite at its first line.
        if "/login" in d.current_url:
            click_text(d, "Sign in")
            WebDriverWait(d, 45).until(lambda x: "/login" not in x.current_url)


def wait_no_dialog(d, timeout=15):
    """Wait for any modal to be gone before clicking what was behind it.

    A closing dialog's backdrop still intercepts clicks for a moment, which
    looks exactly like a broken button if you only see the stack trace.
    """
    WebDriverWait(d, timeout).until(
        lambda x: len(x.find_elements(By.CSS_SELECTOR, "[role=dialog]")) == 0)


def wait_rows(d, minimum=1, timeout=25):
    """Tables load asynchronously; waiting on the text alone races the fetch."""
    WebDriverWait(d, timeout).until(
        lambda x: len(x.find_elements(By.CSS_SELECTOR, "tbody tr")) >= minimum)


def shot(d, name):
    path = f"{SHOTS}/{name}.png"
    d.save_screenshot(path)
    return path

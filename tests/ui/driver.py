"""Selenium helpers. Real Chromium, real clicks, real screenshots."""
from __future__ import annotations

import os, time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

BASE = os.environ.get("WEB_BASE", "http://127.0.0.1:3000")
SHOTS = os.environ.get("SHOT_DIR", "/tmp")


def browser(width=1440, height=950):
    opts = Options()
    opts.binary_location = "/usr/bin/chromium"
    for flag in ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                 f"--window-size={width},{height}"]:
        opts.add_argument(flag)
    return webdriver.Chrome(options=opts, service=Service("/usr/bin/chromedriver"))


def wait(d, selector, timeout=25):
    return WebDriverWait(d, timeout).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, selector)))


def wait_text(d, text, timeout=25):
    WebDriverWait(d, timeout).until(lambda x: text.lower() in x.page_source.lower())


def click_text(d, text, tag="button", timeout=20):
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
    WebDriverWait(d, 25).until(lambda x: "/login" not in x.current_url)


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

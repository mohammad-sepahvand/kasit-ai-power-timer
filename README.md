# Kasit AI Power Timer

A compact Windows desktop widget for scheduling shutdown or sleep and monitoring system resources.

[فارسی](#راهنمای-فارسی) · [English](#english-guide)

## راهنمای فارسی

**پاور تایمر** یک گجت دسکتاپ ویندوز برای زمان‌بندی خاموشی یا خواب و دیدن مصرف CPU، RAM، دیسک و GPU است. نسخهٔ ۱٫۱٫۱ با پایتون و Tkinter روی ویندوز ۱۱ آزمایش شده است.

### استفاده از تایمر

| حالت | رفتار |
| --- | --- |
| **مدت** | ساعت و دقیقه تا انجام کار؛ `۰۱:۰۰` یعنی دقیقاً یک ساعت از همین لحظه. تغییر ساعت ویندوز مدت را دوباره تفسیر نمی‌کند. |
| **ساعت مقصد** | ساعت مشخصِ امروز بر اساس ساعت ویندوز. اگر ساعت گذشته باشد، برنامه آن را خودکار به فردا نمی‌برد. |
| **لغو و تعویق** | پیش از انجام کار می‌توان تایمر را لغو کرد یا ۱۰ دقیقه عقب انداخت. اگر نزدیک موعد وقفه یا تغییر ساعت تشخیص داده شود، تایمر متوقف می‌شود. |

برای بستن یک برنامه، روی یکی از نشانگرهای مصرف دوبار کلیک کن، پنجرهٔ موردنظر را انتخاب کن و درخواست بستن عادی را تأیید کن. پاور برنامه‌ها را اجباری نمی‌بندد؛ اگر برنامه درخواست ذخیره نشان داد، از خود همان برنامه آن را انجام بده. هشدار باتری فقط یادآور است و شارژ را قطع نمی‌کند.

### اجرای محلی، تست و ساخت

در پوشهٔ پروژه، با پایتون دارای Tk روی ویندوز:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -B main.py --demo
.\.venv\Scripts\python.exe -B -m unittest -v test_power
```

دمو هیچ برنامه‌ای را نمی‌بندد و ویندوز را واقعاً خاموش نمی‌کند یا به خواب نمی‌برد. «نمایش ۱۵ث» یک شمارش معکوس کوتاهِ شبیه‌سازی‌شده است. برای اجرای عادی، `--demo` را حذف کن و پیش از فعال کردن تایمر کارت را ذخیره کن.

برای ساخت فایل اجرایی و نصب‌کننده، [Inno Setup 6](https://www.innosetup.com/) را جداگانه نصب کن و مسیر `ISCC.exe` خودت را در دستور جایگزین کن:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\Build-Power.ps1 -IsccPath "C:\path\to\ISCC.exe"
```

خروجی‌ها در `release\1.1.1\` قرار می‌گیرند. اسکریپت پیش از ساخت نصب‌کننده، فایل اجرایی بسته‌بندی‌شده را در حالت بی‌اثر تست می‌کند. این مخزن سورس را منتشر می‌کند، نه نصب‌کنندهٔ بدون امضا. برنامه اطلاعات دستگاه را به اینترنت نمی‌فرستد و تأیید Microsoft Store ندارد.

## English guide

**Kasit AI Power Timer** is a Windows desktop widget for scheduling shutdown or sleep and monitoring CPU, RAM, disk, and GPU activity. Version 1.1.1 was built with Python and Tkinter and tested on Windows 11.

### Using the timer

| Mode | Behavior |
| --- | --- |
| **Duration** | A countdown in hours and minutes. Entering `01:00` means exactly one hour from now. The interval is not reinterpreted when the Windows clock changes. |
| **Clock time** | A specific time today, using the Windows system clock. Past times are rejected rather than silently moved to tomorrow. |
| **Cancel or snooze** | Before the action, cancel or postpone it by ten minutes. If a substantial interruption or clock change is detected near the deadline, the timer stops instead of acting immediately. |

To close a program, double-click a resource gauge, choose a visible window, and confirm the normal close request. This is not a forced termination. If the selected program asks you to save, finish that step in the program itself. The battery threshold is a reminder, not a hardware charge limit.

### Run, test, and build

From the repository folder on Windows, with Python and Tk installed:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -B main.py --demo
.\.venv\Scripts\python.exe -B -m unittest -v test_power
```

Demo mode never performs an actual shutdown, sleep, or application close. The 15-second button runs a simulated countdown. For normal use, remove `--demo` and save open work before arming a timer.

To build the executable and installer, install [Inno Setup 6](https://www.innosetup.com/) separately and substitute the actual path to `ISCC.exe`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\Build-Power.ps1 -IsccPath "C:\path\to\ISCC.exe"
```

Artifacts are written to `release\1.1.1\`. The build script runs a no-effect smoke test on the packaged executable before compiling the installer. This repository publishes source, not an unsigned installer. The app does not send device data over the network and is not approved by the Microsoft Store.

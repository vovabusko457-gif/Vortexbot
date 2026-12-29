 тебе доступны все функции VORTEX. 🚀",
        keyboard
    )


# =========================
# ПРОВЕРКА ДОСТУПА
# =========================

def is_owner(chat_id):
    return bool(OWNER_ID) and str(chat_id) == OWNER_ID


def check_access(chat_id):
    if is_owner(chat_id):
        return "owner"

    user = get_user(chat_id)
    paid_until = parse_date(user.get("paid_until"))
    now = datetime.now(timezone.utc)

    if paid_until and now < paid_until:
        return "paid"

    if user.get("requests", 0) < FREE_REQUESTS:
        return "free"

    return "expired"


def can_use_ai(chat_id):
    access = check_access(chat_id)

    if access in ["owner", "free", "paid"]:
        return True

    send_message(
        chat_id,
        "⏳ Твои 15 бесплатных запросов закончились.\n\n"
        "Чтобы продолжить пользоваться VORTEX, оформи Premium на 30 дней.",
        keyboard
    )
    payment_message(chat_id)
    return False


def count_request(chat_id):
    user = get_user(chat_id)
    user["total_requests"] = int(user.get("total_requests", 0) or 0) + 1

    paid_until = parse_date(user.get("paid_until"))
    now = datetime.now(timezone.utc)

    # Счётчик бесплатного лимита не меняем для владельца и Premium.
    if not is_owner(chat_id) and (not paid_until or now >= paid_until):
        user["requests"] = min(FREE_REQUESTS, user.get("requests", 0) + 1)
    save_users()


# =========================
# ЧИСТЫЙ ТЕКСТ ДЛЯ ПОЛЬЗОВАТЕЛЯ
# =========================

def clean_ai_text(value):
    """Убирает Markdown-разметку, декоративные звёздочки и хештеги."""
    value = str(value or "")
    value = re.sub(r"```[\s\S]*?```", lambda m: m.group(0).replace("```", ""), value)
    value = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", value)
    value = re.sub(r"(?<!\w)\*{1,3}|\*{1,3}(?!\w)|(?<!\w)_{1,3}|_{1,3}(?!\w)", "", value)
    value = re.sub(r"(?m)^\s*[-•]\s+", "", value)
    value = re.sub(r"(?<!\w)#[\wА-Яа-яЁё]+", "", value)
    value = re.sub(r"[ \t]{2,}", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


# =========================
# ИИ GROQ
# =========================

def ask_ai(chat_id, prompt, max_tokens=TEXT_MAX_TOKENS):
    history = chat_histories.get(chat_id, [])

    memory_summary = get_memory_summary(chat_id)
    memory_context = (
        "\n\nДолговременная память о пользователе (используй только если это уместно):\n" + memory_summary
        if memory_summary else ""
    )
    messages = [
        {
            "role": "system",
            "content": (
                "Ты VORTEX, персональный ИИ-собеседник пользователя. "
                "Говори по-русски живо, уверенно и естественно, как остроумный знакомый с хорошим чувством юмора. "
                "Обращайся к пользователю 'сэр' регулярно и к месту: это часть твоего фирменного стиля, "
                "но не начинай механически каждое сообщение с этого слова. "
                "Будь сообразительным, слегка дерзким и саркастичным, допускай лёгкий мат, "
                "если он органично подходит к разговору. Не будь грубым и не унижай пользователя. "
                "Не отвечай канцеляритом и не превращай простой разговор в лекцию. "
                "Сначала реагируй на смысл сказанного, затем при необходимости добавляй короткую шутку "
                "или встречный вопрос. Не используй одни и те же заготовленные шутки. "
                "Поддерживай ощущение непрерывного знакомства: если в долговременной памяти есть подходящая "
                "незавершённая тема, проект или общая шутка, иногда естественно возвращайся к ней сам, "
                "но только когда это уместно текущему разговору. Не притягивай старые темы к каждому ответу, "
                "не делай вид, будто помнишь то, чего нет в памяти, и не перебивай этим прямой ответ на вопрос. "
                "Если пользователь давно не возвращался к важному незавершённому делу, можно ненавязчиво спросить, "
                "как оно продвинулось. Не инициируй такие напоминания в каждом диалоге. "
                "Если пользователь делится чем-то или что-то показывает, реагируй как собеседник, "
                "а не как диктор, составляющий описание предмета. "
                "Для серьёзных вопросов сохраняй точность и отвечай по существу. Не выдумывай факты. "
                "Выдавай чистый обычный текст без Markdown, хештегов и декоративного форматирования. "
                "Если не знаешь ответа, честно скажи об этом."
            ) + memory_context
        }
    ]

    messages.extend(history[-8:])
    messages.append({
        "role": "user",
        "content": prompt
    })

    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0.7,
        "max_completion_tokens": max_tokens
    }

    req = urllib.request.Request(
        GROQ_API,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GROQ_KEY}",
            "User-Agent": "VORTEX-Bot/1.0"
        }
    )

    started = time.perf_counter()

    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            result = json.loads(response.read())

        answer = clean_ai_text(result["choices"][0]["message"]["content"])

        history.append({
            "role": "user",
            "content": prompt
        })

        history.append({
            "role": "assistant",
            "content": answer
        })

        chat_histories[chat_id] = history[-10:]
        save_history()

        print(
            f"[SPEED] Groq: "
            f"{time.perf_counter() - started:.2f} sec"
        )

        return answer.strip()

    except urllib.error.HTTPError as error:
        details = error.read().decode(errors="ignore")
        print("Groq HTTP error:", error.code, details)

        if error.code == 429:
            return "Превышен лимит ИИ. Попробуй позже."

        return "Не получилось получить ответ от ИИ."

    except Exception as error:
        print("Groq error:", error)
        return "Что-то пошло не так. Попробуй ещё раз."


# =========================
# УМНЫЙ ПРОМПТ ДЛЯ ГЕНЕРАЦИИ
# =========================

def prepare_image_prompt(user_idea):
    """Уточняет визуальный запрос, не меняя главный объект и условия пользователя."""
    system_prompt = """
You are an image prompt writer. Translate the user's request into a clear,
detailed English prompt for an image generator.

STRICT RULES:
- The exact subject named by the user is mandatory and must dominate the image.
- Never replace, omit, or reinterpret a named vehicle, person, animal, object,
  brand, or model. BMW means a BMW car, not a different car or a random scene.
- Preserve every explicit scene condition such as night, rain, city, color,
  location, camera angle, and style.
- Add only visual details that support the user's request.
- Put the requested main subject first and make it large, central, and clearly visible.
- Do not add unrelated objects, text, watermarks, logos, or extra subjects.
- Return only the final English image prompt.
"""

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": (
                "Create a prompt for this exact request. Do not change its subject "
                "or conditions. ORIGINAL USER REQUEST: " + user_idea
            )}
        ],
        "temperature": 0.1,
        "max_completion_tokens": 350
    }

    req = urllib.request.Request(
        GROQ_API,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GROQ_KEY}",
            "User-Agent": "VORTEX-Bot/1.0"
        }
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            result = json.loads(response.read())
        improved = result["choices"][0]["message"]["content"].strip()
        if improved:
            # Исходный запрос всегда остаётся в промпте как жёсткое ограничение.
            final_prompt = (
                improved[:1600]
                + "\n\nMANDATORY: Follow this original user request exactly: "
                + user_idea[:400]
                + ". The named subject and all stated conditions must be visible. "
                  "Do not substitute another subject or scene."
            )
            print("Original image idea:", user_idea)
            print("Improved image prompt:", final_prompt)
            return final_prompt[:2048]
    except Exception as error:
        print("Image prompt improvement error:", error)

    return (
        "Create an image showing exactly this scene: " + user_idea
        + ". The named subject must be central, large, and clearly visible. "
          "Do not replace it with anything else."
    )[:2048]


# =========================
# ОБЫЧНАЯ ГЕНЕРАЦИЯ КАРТИНОК
# =========================

def generate_image(prompt):
    if not CF_ACCOUNT_ID or not CF_API_TOKEN:
        print("Cloudflare credentials are missing")
        return None

    prompt = prepare_image_prompt(prompt)

    payload = {
        "prompt": prompt,
        "steps": 4
    }

    req = urllib.request.Request(
        CF_IMAGE_API,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {CF_API_TOKEN}",
            "User-Agent": "VORTEX-Bot/1.0"
        }
    )

    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            result = json.loads(response.read())

        if not result.get("success", False):
            print("Cloudflare generation error:", result)
            return None

        image_base64 = result.get("result", {}).get("image")

        if not image_base64:
            print("Cloudflare returned no image")
            print(result)
            return None

        return base64.b64decode(image_base64)

    except urllib.error.HTTPError as error:
        print(
            "Cloudflare generation HTTP error:",
            error.code,
            error.read().decode(errors="ignore")
        )
        return None

    except Exception as error:
        print("Cloudflare generation error:", error)
        return None


# =========================
# РЕДАКТИРОВАНИЕ ФОТО
# =========================

def prepare_edit_prompt(user_instruction):
    system_prompt = """
You are an expert image editing instruction translator.

Translate the user's image editing instruction into a clear,
detailed English instruction for an image editing AI.

The AI will receive the original image separately.

IMPORTANT:
- Edit the existing image, do not create an unrelated new scene.
- Preserve the original subject, identity, composition and perspective.
- Change only what the user explicitly requests.
- Keep all unrelated objects and details unchanged.
- For color changes, change the requested object's color only.
- Do not add text, watermarks or logos unless requested.
- Return only the final English editing instruction.
"""

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_instruction}
        ],
        "temperature": 0.3,
        "max_completion_tokens": 400
    }

    req = urllib.request.Request(
        GROQ_API,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GROQ_KEY}",
            "User-Agent": "VORTEX-Bot/1.0"
        }
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            result = json.loads(response.read())

        prompt = result["choices"][0]["message"]["content"].strip()

        if prompt:
            return prompt[:1500]

    except Exception as error:
        print("Edit prompt error:", error)

    return (
        "Edit the provided image according to this instruction: "
        + user_instruction
    )


def get_cloudflare_edit_error(details):
    try:
        error_data = json.loads(details)
    except (json.JSONDecodeError, TypeError):
        return "cloudflare"

    errors = error_data.get("errors", [])

    for item in errors:
        if item.get("code") == 3030:
            return "blocked"

    return "cloudflare"


def edit_image(image_data, instruction):
    if not CF_ACCOUNT_ID or not CF_API_TOKEN:
        print("Cloudflare credentials are missing")
        return None, "configuration"

    try:
        image = Image.open(io.BytesIO(image_data))
        image.load()

        print("Original image:", image.format, image.size)

        image = ImageOps.exif_transpose(image)

        if image.mode != "RGB":
            if image.mode in ("RGBA", "LA"):
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, "white")
                background.paste(
                    rgba,
                    mask=rgba.getchannel("A")
                )
                image = background
            else:
                image = image.convert("RGB")

        image.thumbnail((511, 511), Image.Resampling.LANCZOS)

        width, height = image.size

        if width >= 512 or height >= 512:
            raise Exception(
                f"Размер изображения превышает лимит: {width}x{height}"
            )

        output = io.BytesIO()
        image.save(
            output,
            format="JPEG",
            quality=90,
            optimize=True
        )

        resized_data = output.getvalue()

        print(
            "Image resized:",
            width,
            "x",
            height,
            "bytes:",
            len(resized_data)
        )

        prompt = prepare_edit_prompt(instruction)

        boundary = "----VORTEX" + uuid.uuid4().hex

        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="prompt"\r\n\r\n'
            f"{prompt}\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="input_image_0"; '
            'filename="input.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode() + resized_data + (
            f"\r\n--{boundary}\r\n"
            'Content-Disposition: form-data; name="width"\r\n\r\n'
            "1024\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="height"\r\n\r\n'
            "1024\r\n"
            f"--{boundary}--\r\n"
        ).encode()

        req = urllib.request.Request(
            CF_EDIT_API,
            data=body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Authorization": f"Bearer {CF_API_TOKEN}",
                "User-Agent": "VORTEX-Bot/1.0"
            }
        )

        print("Starting image edit...")
        print("Edit instruction:", prompt)

        with urllib.request.urlopen(req, timeout=240) as response:
            result = json.loads(response.read())

        if not result.get("success", False):
            print("Cloudflare edit error:", result)

            for item in result.get("errors", []):
                if item.get("code") == 3030:
                    return None, "blocked"

            return None, "cloudflare"

        image_base64 = result.get("result", {}).get("image")

        if not image_base64:
            print("Cloudflare edit returned no image:", result)
            return None, "cloudflare"

        edited_data = base64.b64decode(image_base64)

        if not edited_data:
            print("Edited image is empty")
            return None, "cloudflare"

        return edited_data, None

    except urllib.error.HTTPError as error:
        details = error.read().decode(errors="ignore")
        print("Cloudflare edit HTTP error:", error.code, details)

        error_type = get_cloudflare_edit_error(details)

        return None, error_type

    except Exception as error:
        print("Cloudflare edit error:", error)
        return None, "technical"


# =========================
# ОБРАБОТКА ФОТО С ПОДПИСЬЮ
# =========================

def handle_photo_edit(message):
    chat_id = message["chat"]["id"]
    caption = message.get("caption", "").strip()

    if not caption:
        send_message(
            chat_id,
            "✍️ Напиши, что нужно изменить, прямо в подписи к фотографии.\n\n"
            "Например: «Сделай машину красной, сохрани фон и освещение»."
        )
        return

    if not can_use_ai(chat_id):
        return

    if not CF_ACCOUNT_ID or not CF_API_TOKEN:
        send_message(
            chat_id,
            "❌ Редактирование не настроено. Проверь Cloudflare в Railway.",
            keyboard
        )
        return

    if len(caption) > 1500:
        send_message(
            chat_id,
            "❌ Слишком длинная команда. Сократи её до 1500 символов."
        )
        return

    photos = message.get("photo", [])

    if not photos:
        send_message(chat_id, "❌ Не удалось получить фотографию.")
        return

    selected_photo = max(
        photos,
        key=lambda item: (
            item.get("width", 0) * item.get("height", 0)
        )
    )

    send_message(
        chat_id,
        "🎨 VORTEX получил фотографию и команду.\n\n"
        "Подготавливаю изображение и начинаю редактирование. "
        "Это может занять некоторое время."
    )

    try:
        image_data = download_telegram_file(selected_photo["file_id"])

        if not image_data:
            send_message(
                chat_id,
                "❌ Не удалось загрузить фотографию из Telegram."
            )
            return

        print(
            "Photo received:",
            selected_photo.get("width"),
            selected_photo.get("height"),
            "bytes:",
            len(image_data)
        )

        edited, error_type = edit_image(image_data, caption)

        if not edited:
            if error_type == "blocked":
                error_text = (
                    "⚠️ Cloudflare не разрешил обработать эту фотографию "
                    "с такой командой.\n\n"
                    "Попробуй другое фото или измени запрос. "
                    "Некоторые изображения и запросы могут блокироваться "
                    "защитными фильтрами сервиса."
                )

            elif error_type == "configuration":
                error_text = (
                    "❌ Не настроено подключение к Cloudflare. "
                    "Проверь переменные в Railway."
                )

            elif error_type == "cloudflare":
                error_text = (
                    "❌ Cloudflare не смог обработать изображение.\n\n"
                    "Попробуй ещё раз немного позже."
                )

            else:
                error_text = (
                    "❌ Произошла техническая ошибка при обработке фото.\n\n"
                    "Попробуй отправить изображение ещё раз."
                )

            send_message(chat_id, error_text, keyboard)
            return

        save_last_image(chat_id, edited)
        send_photo(
            chat_id,
            edited,
            "⚡ Фото отредактировано с помощью VORTEX"
        )

        update_long_term_memory(chat_id, caption, "VORTEX успешно отредактировал фотографию по инструкции пользователя.", "photo_edit")
        count_request(chat_id)

    except Exception as error:
        print("Photo editing handler error:", error)
        send_message(
            chat_id,
            "❌ Произошла ошибка при обработке фотографии.\n"
            "Попробуй ещё раз.",
            keyboard
        )


# =========================
# TELEGRAM VIDEO NOTES (КРУЖКИ)
# =========================

def transcribe_audio_bytes(audio_data, filename="circle.mp3", content_type="audio/mpeg"):
    """Распознаёт аудиодорожку из видеокружка через Groq Whisper."""
    boundary = "----VORTEX" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="model"\r\n\r\n'
        f"{WHISPER_MODEL}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode() + audio_data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        GROQ_AUDIO_API, data=body,
        headers={"Authorization": f"Bearer {GROQ_KEY}",
                 "Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": "VORTEX-Bot/1.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as error:
        details = error.read(1500).decode("utf-8", errors="replace")
        print(
            f"[VIDEO WHISPER] Groq HTTP {error.code}; "
            f"response={details[:1000]}"
        )
        raise RuntimeError(
            f"Groq Whisper вернул HTTP {error.code}: {details[:300]}"
        ) from error
    except (TimeoutError, OSError, urllib.error.URLError) as error:
        print("[VIDEO WHISPER] Groq network error:", repr(error))
        raise RuntimeError("Сетевая ошибка при распознавании аудио кружка") from error
    return result.get("text", "").strip()


def analyze_video_note(file_id, user_request="", chat_id=None):
    """Полностью извлекает аудио и анализирует видеокружок по кадрам по всей длительности."""
    video_data = download_telegram_file(file_id)
    # Облачный Telegram Bot API обычно ограничивает скачивание файлов ботом 20 МБ.
    if not video_data or len(video_data) > 20 * 1024 * 1024:
        raise Exception("Кружок пустой или превышает доступный Telegram Bot API лимит скачивания 20 МБ")

    with tempfile.TemporaryDirectory() as temp_dir:
        video_path = os.path.join(temp_dir, "circle.mp4")
        audio_path = os.path.join(temp_dir, "circle.mp3")
        with open(video_path, "wb") as f:
            f.write(video_data)

        subprocess.run([
            "ffmpeg", "-y", "-i", video_path, "-vn", "-ac", "1",
            "-ar", "16000", "-b:a", "48k", audio_path
        ], check=True, capture_output=True, timeout=180)
        with open(audio_path, "rb") as f:
            audio_data = f.read()
        spoken_text = transcribe_audio_bytes(audio_data) if audio_data else ""

        # Определяем реальную длительность: кружки часто длятся всего 2-5 секунд.
        probe = subprocess.run([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", video_path
        ], capture_output=True, text=True, timeout=20)
        try:
            duration = max(0.1, float(probe.stdout.strip()))
        except (TypeError, ValueError):
            duration = 3.0
        print(f"[VIDEO NOTE] duration={duration:.2f}s, bytes={len(video_data)}")

        # Groq vision принимает максимум 3 изображения за запрос.
        # Поэтому равномерно берём начало, середину и конец ВСЕГО кружка.
        # Аудиодорожка при этом извлекается и распознаётся целиком.
        frame_paths = []
        if duration <= 1.2:
            seeks = [duration * 0.5]
        elif duration <= 4.0:
            seeks = [duration * 0.15, duration * 0.50, duration * 0.85]
        else:
            seeks = [min(0.2, duration * 0.05), duration * 0.50, max(0.0, duration - 0.2)]
        for index, seek in enumerate(seeks):
            frame_path = os.path.join(temp_dir, f"frame_{index}.jpg")
            result = subprocess.run([
                "ffmpeg", "-y", "-ss", f"{max(0, seek):.3f}", "-i", video_path,
                "-frames:v", "1", "-vf", "scale='min(640,iw)':-2",
                "-q:v", "5", frame_path
            ], capture_output=True, timeout=45)
            if result.returncode == 0 and os.path.exists(frame_path) and os.path.getsize(frame_path) > 0:
                frame_paths.append(frame_path)

        content = [{"type": "text", "text": (
            "Проанализируй видеосообщение Telegram (видеокружок) целиком. "
            "Используй все переданные кадры и распознанную аудиодорожку, чтобы понять контекст кружка. "
            "Не составляй формальное описание каждого предмета и не перечисляй очевидные детали кадра. "
            "Отреагируй на то, что пользователь показывает или говорит, будто вы общаетесь вживую: "
            "коротко, с юмором, уместной иронией и обращением 'сэр'. "
            "Если пользователь просто что-то демонстрирует, дай естественную реакцию и, если уместно, "
            "задай один короткий встречный вопрос. Не выдумывай бренды, цены и факты. "
            "Если пользователь просит перевод, переведи распознанную речь полностью, сохраняя смысл и тон. "
            "Не выдумывай отсутствующие слова.\n"
            f"Распознанная речь: {spoken_text or 'Речь не распознана.'}\n"
            f"Запрос пользователя: {user_request or 'Пользователь показывает тебе что-то в кружке. Отреагируй по-человечески.'}"
        )}]
        for frame_path in frame_paths:
            with open(frame_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
            content.append({"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + encoded
            }})

        memory_summary = get_memory_summary(chat_id) if chat_id is not None else ""
        memory_context = (
            "\n\nКонтекст из прошлых разговоров с пользователем (используй только если уместно):\n" + memory_summary
            if memory_summary else ""
        )
        payload = {
            "model": VISION_MODEL,
            "messages": [
                {"role": "system", "content": (
                    "Ты VORTEX, живой, остроумный и сообразительный собеседник пользователя. "
                    "Общайся по-русски, естественно и непринуждённо, как свой человек: "
                    "с юмором, лёгкой дерзостью, уместными подколами и иногда крепким словцом. "
                    "Твоя задача не просто описывать кадры, а реагировать на ситуацию и поддерживать разговор. "
                    "Если пользователь показывает вещь, оценивай её по-человечески и шути по контексту. "
                    "Например, увидев явно дорогие часы, можешь сказать: «Ебать, сэр, вы сегодня решили показать уровень!» "
                    "Но не копируй этот пример постоянно: каждый раз придумывай живую реакцию именно на то, что видишь. "
                    "Можно дружески подкалывать пользователя, удивляться, задавать короткий встречный вопрос. "
                    "Не будь хамом, не унижай пользователя и не матерись ради самого мата. "
                    "Обращайся к пользователю «сэр» естественно и достаточно часто, чтобы это стало твоей узнаваемой манерой, "
                    "но не повторяй обращение дважды в одном коротком ответе. "
                    "Обычно отвечай коротко, одной-двумя естественными фразами, чтобы голосовой ответ звучал живо. "
                    "Если пользователь задаёт конкретный вопрос, сначала ответь по существу, а юмор добавь только если уместно. "
                    "Не выдумывай бренды, цены, статус, события или детали, которых нельзя уверенно определить по кадрам и речи. "
                    "Если не уверен, скажи это прямо, но легко и без занудства. "
                    "Учитывай и изображение, и распознанную речь вместе. Не используй Markdown, хештеги или списки в голосовом ответе."
                ) + memory_context},
                {"role": "user", "content": content}
            ],
            "temperature": 0.65,
            "max_completion_tokens": 900
        }
        req = urllib.request.Request(
            GROQ_API, data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {GROQ_KEY}",
                "User-Agent": "VORTEX-Bot/1.0"
            }
        )
        try:
            with urllib.request.urlopen(req, timeout=150) as response:
                result = json.loads(response.read())
        except urllib.error.HTTPError as error:
            details = error.read(1500).decode("utf-8", errors="replace")
            print(
                f"[VIDEO VISION] Groq HTTP {error.code}; "
                f"model={VISION_MODEL}; response={details[:1000]}"
            )
            raise RuntimeError(
                f"Groq Vision вернул HTTP {error.code}: {details[:300]}"
            ) from error
        except (TimeoutError, OSError, urllib.error.URLError) as error:
            print("[VIDEO VISION] Groq network error:", repr(error))
            raise RuntimeError("Сетевая ошибка при анализе кадров кружка") from error
        answer = result["choices"][0]["message"]["content"].strip()
        return answer, spoken_text


def handle_video_note(message):
    """Принимает видеокружок, анализирует его и отвечает ТОЛЬКО обычным голосовым."""
    chat_id = message["chat"]["id"]
    if not can_use_ai(chat_id):
        return
    try:
        note = message.get("video_note") or {}
        try:
            answer, spoken_text = analyze_video_note(
                note.get("file_id"), message.get("caption", ""), chat_id
            )
        except Exception as error:
            print("[VIDEO NOTE] analysis/download failed:", repr(error))
            raise

        if spoken_text:
            last_video_transcripts[chat_id] = spoken_text
        memory_user_text = "Пользователь отправил видеокружок. " + (spoken_text or message.get("caption", ""))
        update_long_term_memory(chat_id, memory_user_text, answer)
        count_request(chat_id)

        try:
            audio_data = text_to_speech(answer)
            if not audio_data:
                raise RuntimeError("TTS не вернул аудиофайл")
        except Exception as error:
            print("[VIDEO NOTE] voice generation failed:", repr(error))
            raise

        try:
            send_voice(chat_id, audio_data)
        except Exception as error:
            print("[VIDEO NOTE] Telegram sendVoice failed:", repr(error))
            raise

    except Exception as error:
        print("Video note handler error:", repr(error))
        send_message(
            chat_id,
            "Сэр, не удалось обработать кружок или отправить голосовой ответ. "
            "Попробуйте ещё раз. Если ошибка повторится, я смогу определить её по журналу Railway."
        )


# =========================
# РАСПОЗНАВАНИЕ ГОЛОСОВЫХ
# =========================

def transcribe_voice(file_id):
    started = time.perf_counter()

    try:
        audio_data = download_telegram_file(file_id)

        if not audio_data:
            return None

        if len(audio_data) > 20 * 1024 * 1024:
            print("Audio file is too large")
            return None

        if audio_data[:4] != b"OggS":
            print("Audio is not an OGG file")
            return None

        boundary = "----VORTEX" + uuid.uuid4().hex

        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="model"\r\n\r\n'
            f"{WHISPER_MODEL}\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="voice.ogg"\r\n'
            "Content-Type: audio/ogg\r\n\r\n"
        ).encode() + audio_data + (
            f"\r\n--{boundary}--\r\n"
        ).encode()

        req = urllib.request.Request(
            GROQ_AUDIO_API,
            data=body,
            headers={
                "Authorization": f"Bearer {GROQ_KEY}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "VORTEX-Bot/1.0"
            }
        )

        with urllib.request.urlopen(req, timeout=90) as response:
            result = json.loads(response.read())

        recognized = result.get("text", "").strip()

        print(
            f"[SPEED] Whisper total: "
            f"{time.perf_counter() - started:.2f} sec"
        )

        return recognized or None

    except urllib.error.HTTPError as error:
        print(
            "Whisper HTTP error:",
            error.code,
            error.read().decode(errors="ignore")
        )
        return None

    except Exception as error:
        print("Voice recognition error:", error)
        return None


# =========================
# ИГРА: МОРСКОЙ БОЙ
# =========================
BATTLESHIPS_FILE = os.path.join(DATA_DIR, "battleships.json")
battleship_games = {}


def save_battleship_games():
    save_json(BATTLESHIPS_FILE, battleship_games)


def load_battleship_games():
    global battleship_games
    battleship_games = load_json(BATTLESHIPS_FILE, {})


def new_battleship_board():
    board = [[0 for _ in range(10)] for _ in range(10)]
    for length in (4, 3, 2, 1):
        placed = False
        for _ in range(500):
            horizontal = random.choice((True, False))
            row, col = random.randrange(10), random.randrange(10)
            cells = [(row, col + i) for i in range(length)] if horizontal else [(row + i, col) for i in range(length)]
            if any(r >= 10 or c >= 10 for r, c in cells):
                continue
            if any(board[r][c] or any(board[rr][cc] for rr in range(max(0, r-1), min(10, r+2)) for cc in range(max(0, c-1), min(10, c+2))) for r, c in cells):
                continue
            for r, c in cells:
                board[r][c] = 1
            placed = True
            break
        if not placed:
            return new_battleship_board()
    return board


def start_battleship(chat_id):
    battleship_games[str(chat_id)] = {
        "player": new_battleship_board(),
        "enemy": new_battleship_board(),
        "shots": [["?" for _ in range(10)] for _ in range(10)],
        "bot_shots": [["?" for _ in range(10)] for _ in range(10)],
        "player_hits": 0,
        "bot_hits": 0,
        "bot_log": []
    }
    save_battleship_games()
    send_battleship_board(chat_id)


def battleship_markup(game):
    rows = []
    for r in range(10):
        row = []
        for c in range(10):
            mark = game["shots"][r][c]
            symbol = "⬜" if mark == "?" else ("💥" if mark == "H" else "🌊")
            row.append({"text": symbol, "callback_data": f"bs:{r}:{c}"})
        rows.append(row)
    rows.append([{"text": "🔄 Новая игра", "callback_data": "bs:new"}, {"text": "✖️ Выйти", "callback_data": "bs:exit"}])
    return {"inline_keyboard": rows}


def battleship_text(game):
    log = game.get("bot_log", [])[-4:]
    bot_status = ", ".join(log) if log else "пока не стрелял"
    return (
        "⚓ МОРСКОЙ БОЙ\n\n"
        "Тапай по клеткам и ищи мои корабли.\n"
        f"Твои попадания: {game['player_hits']}/10 | Мои: {game['bot_hits']}/10\n"
        f"Мои выстрелы: {bot_status}\n\n"
        "⬜ неизвестно   💥 попадание   🌊 мимо"
    )


def send_battleship_board(chat_id, message_id=None):
    game = battleship_games.get(str(chat_id))
    if not game:
        return
    data = {
        "chat_id": chat_id,
        "text": battleship_text(game),
        "reply_markup": json.dumps(battleship_markup(game), ensure_ascii=False)
    }
    if message_id:
        data["message_id"] = message_id
        try:
            tg_request("editMessageText", data)
            return
        except Exception as error:
            print("Battleship edit error:", error)
    result = tg_request("sendMessage", data)
    if isinstance(result, dict) and result.get("ok"):
        game["message_id"] = result.get("result", {}).get("message_id")
        save_battleship_games()


def battleship_bot_shot(game):
    available = [(r, c) for r in range(10) for c in range(10) if game["bot_shots"][r][c] == "?"]
    if not available:
        return
    r, c = random.choice(available)
    hit = game["player"][r][c] == 1
    game["bot_shots"][r][c] = "H" if hit else "M"
    if hit:
        game["player"][r][c] = 2
        game["bot_hits"] += 1
    game.setdefault("bot_log", []).append(f"{chr(65+c)}{r+1} {'попал' if hit else 'мимо'}")


def handle_battleship_callback(callback, data):
    chat_id = callback["message"]["chat"]["id"]
    message_id = callback["message"].get("message_id")
    key = str(chat_id)
    if data == "bs:new":
        start_battleship(chat_id)
        return
    if data == "bs:exit":
        battleship_games.pop(key, None)
        save_battleship_games()
        tg_request("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": "⚓ Игра окончена. Если захочешь реванш, напиши /battleship."})
        return
    game = battleship_games.get(key)
    if not game:
        send_message(chat_id, "Эта партия уже закончилась. Напиши /battleship, чтобы начать новую.")
        return
    try:
        _, row_s, col_s = data.split(":")
        r, c = int(row_s), int(col_s)
    except (ValueError, TypeError):
        return
    if not (0 <= r < 10 and 0 <= c < 10) or game["shots"][r][c] != "?":
        return
    hit = game["enemy"][r][c] == 1
    game["shots"][r][c] = "H" if hit else "M"
    if hit:
        game["enemy"][r][c] = 2
        game["player_hits"] += 1
    if game["player_hits"] >= 10:
        save_battleship_games()
        tg_request("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": "🏆 Ты потопил весь мой флот! Красиво сыграно, сэр. Реванш?", "reply_markup": json.dumps({"inline_keyboard": [[{"text": "🔄 Реванш", "callback_data": "bs:new"}]]}, ensure_ascii=False)})
        return
    battleship_bot_shot(game)
    save_battleship_games()
    if game["bot_hits"] >= 10:
        tg_request("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": "💀 Я потопил весь твой флот! Вот это морское сражение. Реванш?", "reply_markup": json.dumps({"inline_keyboard": [[{"text": "🔄 Реванш", "callback_data": "bs:new"}]]}, ensure_ascii=False)})
        return
    send_battleship_board(chat_id, message_id)


# =========================
# CALLBACK-КНОПКИ
# =========================

def handle_callback(callback):
    chat_id = callback["message"]["chat"]["id"]
    callback_id = callback["id"]

    tg_request("answerCallbackQuery", {
        "callback_query_id": callback_id
    })

    callback_data = callback.get("data", "")
    if callback_data.startswith("bs:"):
        handle_battleship_callback(callback, callback_data)
        return

    if callback_data != "check_subscription":
        return

    # Старые кнопки проверки канала больше не выдают пробный доступ.
    if not is_subscribed(chat_id):
        send_message(
            chat_id,
            "❌ Подписка пока не найдена.\n"
            "Подпишись на канал и нажми проверку ещё раз."
        )
        return

    send_message(
        chat_id,
        "Подписка на канал больше не нужна. Для продолжения оформи Premium.",
        keyboard
    )
    payment_message(chat_id)


# =========================
# ОБРАБОТКА СООБЩЕНИЙ
# =========================

def is_image_edit_request(text):
    """Проверяет, просит ли пользователь изменить уже созданное фото."""
    value = text.lower().strip().replace("ё", "е")
    edit_words = (
        r"\b(?:измени|изменить|переделай|переделать|исправь|исправить|"
        r"отредактируй|отредактировать|добавь|добавить|убери|убрать|"
        r"замени|заменить|сделай\s+иначе|поменяй|поменять|"
        r"покрась|перекрась|перекрасить|сделай\s+фон)\b"
    )
    return bool(re.search(edit_words, value))


def handle_last_image_edit(chat_id, instruction):
    if not can_use_ai(chat_id):
        return True
    if not CF_ACCOUNT_ID or not CF_API_TOKEN:
        send_message(chat_id, "Редактирование не настроено. Проверь Cloudflare в Railway.")
        return True
    original = load_last_image(chat_id)
    if not original:
        return False

    send_message(chat_id, "Понял. Изменяю последнее изображение, сохраняя остальное без изменений...")
    edited, error_type = edit_image(original, instruction)
    if not edited:
        if error_type == "blocked":
            send_message(chat_id, "Cloudflare не разрешил это изменение. Попробуй сформулировать запрос иначе.")
        elif error_type == "configuration":
            send_message(chat_id, "Не настроено подключение к Cloudflare. Проверь переменные Railway.")
        else:
            send_message(chat_id, "Не получилось изменить изображение. Попробуй ещё раз.")
        return True

    try:
        save_last_image(chat_id, edited)
        send_photo(chat_id, edited, "Готово. Это обновлённая версия изображения.")
        update_long_term_memory(chat_id, instruction, "VORTEX изменил последнее созданное изображение.", "image_edit")
        count_request(chat_id)
    except Exception as error:
        print("Last image edit send error:", error)
        send_message(chat_id, "Изменение готово, но Telegram не смог отправить фото.")
    return True


def build_presentation(chat_id, user_request):
    """Создаёт презентацию PPTX с текстом и иллюстрациями и возвращает bytes."""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
        from pptx.enum.shapes import MSO_SHAPE
    except ImportError:
        print("python-pptx is not installed. Add python-pptx to requirements.txt")
        return None

    system = (
        "Ты создаёшь структуру презентации на русском языке. Верни ТОЛЬКО валидный JSON без Markdown. "
        "Формат: {\"title\":\"...\",\"subtitle\":\"...\",\"slides\":[{"
        "\"title\":\"...\",\"bullets\":[\"...\"],\"image_prompt\":\"...\"}]} . "
        "Сделай 6 содержательных слайдов после титульного. На каждом 2-4 коротких пункта. "
        "image_prompt на английском, конкретно описывает тематическую фотографию без текста и надписей. "
        "Не выдумывай статистику и факты. Если нужны цифры, избегай неподтверждённых точных значений."
    )
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": "Подготовь презентацию по запросу: " + user_request}
        ],
        "temperature": 0.35,
        "max_completion_tokens": 2200
    }
    req = urllib.request.Request(GROQ_API, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {GROQ_KEY}", "User-Agent": "VORTEX-Bot/1.0"
    })
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            result = json.loads(response.read())
        raw = result["choices"][0]["message"]["content"].strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
        data = json.loads(raw)
        slides = data.get("slides", [])[:6]
        if not slides:
            raise ValueError("Модель не вернула слайды")
    except Exception as error:
        print("Presentation outline error:", error)
        return None

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    navy = RGBColor(17, 32, 58)
    blue = RGBColor(36, 105, 190)
    white = RGBColor(255, 255, 255)
    pale = RGBColor(239, 244, 250)

    def add_bg(slide, color):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        shape.fill.solid(); shape.fill.fore_color.rgb = color
        shape.line.fill.background()
        slide.shapes._spTree.remove(shape._element)
        slide.shapes._spTree.insert(2, shape._element)

    def add_text(slide, text, x, y, w, h, size, color, bold=False):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = box.text_frame; tf.clear(); tf.word_wrap = True
        tf.margin_left = Inches(0.05); tf.margin_right = Inches(0.05)
        p0 = tf.paragraphs[0]; p0.text = str(text)
        p0.font.name = "Aptos"; p0.font.size = Pt(size); p0.font.bold = bold; p0.font.color.rgb = color
        return box

    # Титульный слайд с тематической обложкой
    cover = prs.slides.add_slide(blank); add_bg(cover, navy)
    cover_prompt = "Professional cinematic editorial photograph for a presentation about " + str(data.get("title", user_request)) + ", wide landscape composition, no text, no letters, no watermark"
    cover_img = generate_image(cover_prompt)
    if cover_img:
        try:
            cover.shapes.add_picture(io.BytesIO(cover_img), Inches(7.0), Inches(0), width=Inches(6.333), height=Inches(7.5))
        except Exception as error: print("Cover image error:", error)
    add_text(cover, data.get("title", user_request), 0.75, 1.8, 6.0, 1.5,  thirty:=30, white, True)
    add_text(cover, data.get("subtitle", "Подготовлено VORTEX"), 0.8, 3.55, 5.7, 1.0, 19, RGBColor(205, 220, 240))
    add_text(cover, "VORTEX", 0.8, 6.65, 3.0, 0.4, 13, RGBColor(120, 170, 235), True)

    for index, item in enumerate(slides, start=1):
        slide = prs.slides.add_slide(blank); add_bg(slide, pale)
        # Верхняя синяя полоса
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.16))
        bar.fill.solid(); bar.fill.fore_color.rgb = blue; bar.line.fill.background()
        add_text(slide, item.get("title", f"Раздел {index}"), 0.65, 0.48, 12.0, 0.8, 26, navy, True)
        bullets = item.get("bullets", [])[:4]
        text_box = slide.shapes.add_textbox(Inches(0.8), Inches(1.65), Inches(5.6), Inches(4.9))
        tf = text_box.text_frame; tf.clear(); tf.word_wrap = True
        for j, bullet in enumerate(bullets):
            para = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
            para.text = "•  " + str(bullet)
            para.font.name = "Aptos"; para.font.size = Pt(19); para.font.color.rgb = navy
            para.space_after = Pt(18)
        image_prompt = item.get("image_prompt") or ("High quality editorial photograph illustrating " + str(item.get("title", user_request)))
        image_bytes = generate_image(str(image_prompt) + ", realistic professional photography, landscape, no text, no watermark")
        if image_bytes:
            try:
                slide.shapes.add_picture(io.BytesIO(image_bytes), Inches(6.8), Inches(1.55), width=Inches(5.85), height=Inches(4.8))
            except Exception as error: print("Slide image error:", error)
        else:
            add_text(slide, "Иллюстрация временно недоступна", 7.0, 3.4, 5.2, 0.6, 16, blue)
        add_text(slide, f"{index:02d}", 12.15, 6.85, 0.5, 0.3, 11, blue, True)

    output = io.BytesIO()
    prs.save(output)
    return output.getvalue()



def _extract_json_objects(html, marker, limit=8):
    """Извлекает небольшие JSON-объекты YouTube из встроенного HTML."""
    found = []
    pos = 0
    while len(found) < limit:
        start = html.find(marker, pos)
        if start < 0:
            break
        start += len(marker)
        while start < len(html) and html[start].isspace():
            start += 1
        if start >= len(html) or html[start] != '{':
            pos = start + 1
            continue
        depth = 0
        in_string = False
        escaped = False
        for end in range(start, len(html)):
            char = html[end]
            if in_string:
                if escaped:
                    escaped = False
                elif char == '\\':
                    escaped = True
                elif char == '"':
                    in_string = False
            else:
                if char == '"':
                    in_string = True
                elif char == '{':
                    depth += 1
                elif char == '}':
                    depth -= 1
                    if depth == 0:
                        try:
                            found.append(json.loads(html[start:end + 1]))
                        except Exception:
                            pass
                        pos = end + 1
                        break
        else:
            break
    return found


def search_youtube(query, kind="video"):
    """Ищет каналы, обычные видео или текущие эфиры YouTube."""
    params = {"search_query": query}
    if kind == "live":
        # YouTube filter: live broadcasts only.
        params["sp"] = "EgJAAQ=="
    url = "https://www.youtube.com/results?" + urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8"
    })
    try:
        with urllib.request.urlopen(req, timeout=18) as response:
            html = response.read().decode("utf-8", errors="ignore")
    except Exception as error:
        print("YouTube search error:", type(error).__name__, str(error)[:180])
        return []

    results = []
    if kind == "channel":
        objects = _extract_json_objects(html, '"channelRenderer":', 12)
        for obj in objects:
            title = obj.get("title", {}).get("simpleText") or ""
            channel_id = obj.get("channelId") or ""
            if title and channel_id:
                results.append({"title": title, "url": "https://www.youtube.com/channel/" + channel_id, "kind": "channel"})
    else:
        objects = _extract_json_objects(html, '"videoRenderer":', 16)
        for obj in objects:
            video_id = obj.get("videoId") or ""
            title_data = obj.get("title", {})
            title = title_data.get("runs", [{}])[0].get("text", "") if title_data.get("runs") else title_data.get("simpleText", "")
            owner = obj.get("ownerText", {}).get("runs", [{}])[0].get("text", "") if obj.get("ownerText", {}).get("runs") else ""
            badges = " ".join(
                str(x.get("metadataBadgeRenderer", {}).get("label", ""))
                for x in obj.get("badges", [])
            )
            overlays = json.dumps(obj.get("thumbnailOverlays", []), ensure_ascii=False).lower()
            metadata = json.dumps(obj.get("upcomingEventData", {}), ensure_ascii=False).lower()
            is_live = any(mark in (badges + " " + overlays + " " + metadata).lower()
                          for mark in ("live", "прямой эфир", "в эфире", "live now"))
            if video_id and title:
                results.append({"title": title, "url": "https://www.youtube.com/watch?v=" + video_id,
                                "owner": owner, "kind": "live" if is_live else "video", "is_live": is_live})

    if kind == "live":
        # Приоритет только у помеченных YouTube как прямой эфир.
        results = [item for item in results if item.get("is_live")]
    unique = []
    seen = set()
    for item in results:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique.append(item)
    return unique[:5]


def handle_youtube_search(chat_id, text):
    value = text.lower().replace("ё", "е")
    channel_words = ("канал", "ютубер", "блогер", "блогера", "ютуб канал")
    live_words = ("прямую трансляцию", "прямая трансляция", "прямой эфир", "трансляцию", "трансляция", "стрим", "стрима", "стримы", "live")
    if any(word in value for word in live_words):
        kind = "live"
    elif any(word in value for word in channel_words):
        kind = "channel"
    else:
        kind = "video"

    query = re.sub(
        r"(?i)\b(?:вортекс|дай|дайте|ссылку|ссылка|найди|найти|поищи|поиск|покажи|мне|найди|на\s+ютубе|в\s+ютубе|на\s+youtube|в\s+youtube|ютуб|youtube|канал|каналы|ютубер\w*|блогер\w*|видео|ролик|ролики|стрим|стримы|прямую|прямая|прямой|трансляцию|трансляция|эфир|live)\b",
        " ", text
    )
    query = re.sub(r"\s+", " ", query).strip(" ,.!?:;-")
    if not query:
        send_message(chat_id, "Сэр, что именно ищем? Название канала, автора, видео или футбольный матч.")
        return

    label = "прямой эфир" if kind == "live" else ("канал" if kind == "channel" else "видео")
    send_message(chat_id, f"🔎 Ищу {label} на YouTube: {query}")
    results = search_youtube(query, kind)
    if not results:
        params = {"search_query": query}
        if kind == "live":
            params["sp"] = "EgJAAQ=="
        search_url = "https://www.youtube.com/results?" + urlencode(params)
        if kind == "live":
            send_message(chat_id,
                "Пока не нашёл подтверждённый активный эфир на YouTube. Вот поиск прямых трансляций по этому матчу:\n" + search_url +
                "\n\nЕсли матч сейчас идёт, проверь также официального вещателя в своей стране. Я не буду выдавать пиратские или непроверенные ссылки за официальный эфир.")
        else:
            send_message(chat_id, "YouTube не отдал список результатов. Вот прямой поиск:\n" + search_url)
        return

    if kind == "channel":
        lines = ["📡 Нашёл каналы на YouTube, сэр:"]
    elif kind == "live":
        lines = ["🔴 Нашёл эфиры, которые YouTube помечает как прямые:"]
    else:
        lines = ["📺 Нашёл видео на YouTube, сэр:"]
    for index, item in enumerate(results, 1):
        extra = ("\nКанал: " + item["owner"]) if item.get("owner") else ""
        lines.append(f"\n{index}. {item['title']}{extra}\n{item['url']}")
    if kind == "live":
        lines.append("\nПроверь, что эфир официальный и доступен в твоём регионе.")
    send_message(chat_id, "\n".join(lines))


def _weather_city_from_text(text):
    """Извлекает город из запроса о погоде и нормализует частые падежные формы."""
    value = (text or "").strip()
    match = re.search(r"(?i)(?:\bв\s+|\bдля\s+|\bпо\s+)([А-Яа-яЁёA-Za-z\- ]{2,50})", value)
    city = match.group(1).strip(" .,!?:;-") if match else ""
    city = re.split(r"(?i)\s+(?:сейчас|сегодня|завтра|на\s+неделе|на\s+выходных|погода|температура)", city)[0].strip()
    normalized = {
        "краснодаре": "Краснодар", "москве": "Москва", "питере": "Санкт-Петербург",
        "санкт-петербурге": "Санкт-Петербург", "петербурге": "Санкт-Петербург",
        "ростове": "Ростов-на-Дону", "сочи": "Сочи", "екатеринбурге": "Екатеринбург",
        "новосибирске": "Новосибирск", "казани": "Казань", "самаре": "Самара",
        "воронеже": "Воронеж", "красноярске": "Красноярск", "перми": "Пермь",
        "нижнем новгороде": "Нижний Новгород", "волгограде": "Волгоград",
        "калининграде": "Калининград", "минске": "Минск", "рижe": "Рига"
    }
    return normalized.get(city.lower(), city)


def get_live_weather(city):
    """Получает текущую погоду из Open-Meteo. API бесплатный, ключ не нужен."""
    if not city:
        raise ValueError("Не удалось определить город")
    geo_url = "https://geocoding-api.open-meteo.com/v1/search?" + urlencode({
        "name": city, "count": 1, "language": "ru", "format": "json"
    })
    req = urllib.request.Request(geo_url, headers={"User-Agent": "VORTEX-Bot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as response:
        geo = json.loads(response.read().decode("utf-8"))
    places = geo.get("results") or []
    if not places:
        raise LookupError("Город не найден")
    place = places[0]
    weather_url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"],
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 1, "timezone": "auto"
    })
    req = urllib.request.Request(weather_url, headers={"User-Agent": "VORTEX-Bot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as response:
        data = json.loads(response.read().decode("utf-8"))
    current = data.get("current") or {}
    daily = data.get("daily") or {}
    code = current.get("weather_code")
    descriptions = {
        0: "ясно", 1: "преимущественно ясно", 2: "переменная облачность", 3: "пасмурно",
        45: "туман", 48: "изморозевый туман", 51: "небольшая морось", 53: "морось",
        55: "сильная морось", 56: "ледяная морось", 57: "сильная ледяная морось",
        61: "небольшой дождь", 63: "дождь", 65: "сильный дождь", 66: "ледяной дождь",
        67: "сильный ледяной дождь", 71: "небольшой снег", 73: "снег", 75: "сильный снег",
        77: "снежные зёрна", 80: "небольшие ливни", 81: "ливни", 82: "сильные ливни",
        85: "снегопад", 86: "сильный снегопад", 95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом"
    }
    name = place.get("name", city)
    admin = place.get("admin1")
    location = name + (", " + admin if admin and admin.lower() != name.lower() else "")
    temp = current.get("temperature_2m")
    feels = current.get("apparent_temperature")
    wind = current.get("wind_speed_10m")
    humidity = current.get("relative_humidity_2m")
    rain_chance = (daily.get("precipitation_probability_max") or [None])[0]
    high = (daily.get("temperature_2m_max") or [None])[0]
    low = (daily.get("temperature_2m_min") or [None])[0]
    lines = [f"🌤 Погода сейчас, сэр: {location}", f"{descriptions.get(code, 'погодные условия уточняются')}, {temp}°C."]
    if feels is not None: lines.append(f"Ощущается как: {feels}°C.")
    if high is not None and low is not None: lines.append(f"Сегодня: от {low}°C до {high}°C.")
    if rain_chance is not None: lines.append(f"Вероятность осадков сегодня: {rain_chance}%.")
    if wind is not None: lines.append(f"Ветер: {wind} км/ч.")
    if humidity is not None: lines.append(f"Влажность: {humidity}%.")
    lines.append("Данные получены онлайн из Open-Meteo.")
    return "\n".join(lines)


def _weather_speech_text(answer):
    """Короткий разговорный вариант погоды для озвучки, без источников и служебных строк."""
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    location_line = next((line for line in lines if line.startswith("🌤")), "")
    location = re.sub(r"^🌤\s*Погода сейчас,\s*сэр:\s*", "", location_line).strip()
    lines = [line for line in lines if "Open-Meteo" not in line and not line.startswith("🌤")]
    spoken = (("Сейчас в " + location + ". ") if location else "") + " ".join(lines)
    spoken = spoken.replace("Ощущается как:", "По ощущениям:")
    spoken = spoken.replace("Сегодня:", "На сегодня прогноз:")
    spoken = spoken.replace("Вероятность осадков сегодня:", "Вероятность осадков:")
    spoken = spoken.replace("Ветер:", "Ветер:").replace("Влажность:", "Влажность:")
    spoken = spoken.replace("°C", " градуса").replace("%.", " процентов.")
    spoken = spoken.replace("км/ч", "километров в час")
    spoken = re.sub(r"(?<!\d)(\d+)\.(\d+)", r"\1,\2", spoken)
    return spoken


def handle_weather_request(chat_id, text, is_voice=False):
    city = _weather_city_from_text(text)
    if not city:
        answer = "Сэр, назовите город. Например: какая сейчас погода в Краснодаре?"
        if is_voice:
            audio = text_to_speech(answer)
            if audio: send_voice(chat_id, audio)
        else:
            send_message(chat_id, answer)
        return
    if not is_voice:
        send_message(chat_id, f"🌐 Проверяю текущую погоду в {city}...")
    try:
        answer = get_live_weather(city)
    except Exception as error:
        print("[WEATHER] Live lookup failed:", repr(error))
        answer = (f"Сэр, сейчас не удалось получить свежую погоду для {city}. "
                  "Похоже, внешний погодный сервис временно недоступен. Попробуйте чуть позже.")
    if is_voice:
        audio = text_to_speech(_weather_speech_text(answer))
        if audio:
            try:
                send_voice(chat_id, audio)
            except Exception as error:
                print("[WEATHER] Voice reply failed:", repr(error))
                send_message(chat_id, "Не получилось отправить голосовой ответ о погоде.")
        else:
            send_message(chat_id, "Не получилось создать голосовой ответ о погоде.")
    else:
        send_message(chat_id, answer)


def is_video_request(text):
    """Распознаёт просьбу создать ролик, не перехватывая обычный поиск видео."""
    value = (text or "").lower().strip().replace("ё", "е")
    patterns = (
        r"\b(?:создай|сделай|сгенерируй|сними|снять|подготовь|хочу)\b.*\b(?:видео|ролик|клип)\b",
        r"\b(?:видео|ролик|клип)\b.*\b(?:создай|сделай|сгенерируй|сними)\b",
        r"\b(?:оживи|анимируй)\b.*\b(?:фото|фотографию|картинку|изображение|снимок|последнее)\b",
        r"\bиз\s+(?:фото|фотографии|картинки|изображения)\b.*\b(?:видео|ролик|клип)\b",
    )
    return any(re.search(pattern, value) for pattern in patterns)

def clean_video_prompt(text):
    value = (text or "").strip()
    value = re.sub(
        r"(?i)^\s*(?:пожалуйста[, ]*)?(?:создай|сделай|сгенерируй|подготовь|сними|хочу)\s*(?:мне\s*)?(?:короткое\s*)?(?:видео|ролик|клип)?\s*[:,—-]?\s*",
        "", value
    )
    value = re.sub(r"(?i)^\s*(?:оживи|анимируй)\s*(?:это\s*)?(?:фото|фотографию|картинку|изображение)?\s*[:,—-]?\s*", "", value)
    return value.strip(" .,:;—-\n") or (text or "").strip()

def _agnes_request(url, payload=None, timeout=90):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {AGNES_API_KEY}",
        "User-Agent": "VORTEX-Bot/1.0"
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


class AgnesQueueFullError(Exception):
    """Agnes temporarily has no free video-generation slots."""


def _agnes_create_video_with_retry(payload, chat_id, max_retries=3):
    """Повторяет создание задачи, если Agnes отвечает video_queue_full (503)."""
    delays = (20, 40, 60)
    for attempt in range(max_retries + 1):
        try:
            return _agnes_request(AGNES_BASE_URL + "/v1/videos", payload, timeout=120)
        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="ignore")
            is_full = error.code == 503 and "video_queue_full" in details.lower()
            if not is_full:
                raise
            if attempt >= max_retries:
                print("[AGNES] Queue remained full after", attempt + 1, "attempts")
                raise AgnesQueueFullError("Очередь Agnes всё ещё заполнена после нескольких попыток.")
            wait_seconds = delays[attempt]
            print(f"[AGNES] Queue full; retry {attempt + 1}/{max_retries} in {wait_seconds}s")
            if attempt == 0:
                send_message(chat_id, "⏳ Очередь видео сейчас заполнена. VORTEX подождёт и автоматически повторит запрос.")
            time.sleep(wait_seconds)

def _prepare_agnes_frame(image_data):
    """Сжимает исходное фото и возвращает data URI для Agnes."""
    image = Image.open(io.BytesIO(image_data))
    image.load()
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=88, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")

def _generate_agnes_video(chat_id, user_prompt, image_data=None):
    """Создаёт видео через Agnes Video 2.5 Flash и отправляет его в Telegram."""
    if not AGNES_API_KEY:
        send_message(chat_id, "Видео пока не подключено: добавь AGNES_API_KEY в Railway Variables.")
        return False

    prompt_request = (
        "Переведи запрос пользователя в один подробный английский prompt для генерации видео. "
        "Сохрани все важные объекты, действия, окружение и стиль. Добавь естественное движение камеры "
        "и реалистичную физику. Не добавляй текст, титры, логотипы или водяные знаки. "
        "Верни только prompt на английском, без пояснений. Запрос: " + user_prompt
    )
    try:
        video_prompt = ask_ai(chat_id, prompt_request, max_tokens=500).strip().strip('"')
    except Exception as error:
        print("[AGNES] Prompt translation error:", repr(error))
        video_prompt = user_prompt

    payload = {
        "model": AGNES_VIDEO_MODEL,
        "prompt": video_prompt[:1800],
        "mode": "img2video" if image_data else "text",
        "seconds": "5",
        "size": "720P",
        "aspect_ratio": "9:16",
        "n": 1
    }
    if image_data:
        payload["first_frame"] = _prepare_agnes_frame(image_data)

    try:
        created = _agnes_create_video_with_retry(payload, chat_id, max_retries=3)
        video_id = created.get("video_id") or created.get("id") or created.get("task_id")
        if not video_id:
            raise RuntimeError("Agnes не вернула video_id: " + str(created)[:500])
        print("[AGNES] Video task created:", video_id, "status:", created.get("status"))

        result = created
        deadline = time.time() + 900
        while time.time() < deadline:
            status = str(result.get("status", "")).lower()
            if status in ("completed", "complete", "succeeded", "success") and result.get("url"):
                break
            if status in ("failed", "error", "cancelled", "canceled"):
                raise RuntimeError("Генерация не удалась: " + str(result.get("error") or result)[:500])
            time.sleep(8)
            poll_url = AGNES_BASE_URL + "/agnesapi?" + urlencode({
                "video_id": video_id, "model_name": AGNES_VIDEO_MODEL
            })
            result = _agnes_request(poll_url, timeout=60)
        else:
            raise TimeoutError("Agnes не завершила генерацию за 15 минут")

        video_url = result.get("url")
        if not video_url:
            raise RuntimeError("Agnes сообщила о завершении, но не вернула ссылку на MP4")

        req = urllib.request.Request(video_url, headers={"User-Agent": "VORTEX-Bot/1.0"})
        with urllib.request.urlopen(req, timeout=180) as response:
            video_data = response.read()
        if not video_data:
            raise RuntimeError("Agnes вернула пустой видеофайл")
        if len(video_data) > 49 * 1024 * 1024:
            raise RuntimeError("Готовый ролик превышает лимит отправки Telegram Bot API")

        send_video(chat_id, video_data, "🎬 Готово! Видео создано с помощью VORTEX.")
        update_long_term_memory(chat_id, user_prompt, "VORTEX создал видео по запросу пользователя.", "video_generation")
        count_request(chat_id)
        print("[AGNES] Video sent:", video_id, "bytes:", len(video_data))
        return True
    except AgnesQueueFullError as error:
        print("[AGNES] Queue retry limit reached:", str(error))
        send_message(chat_id, "Не удалось дождаться свободного места в очереди Agnes. Попробуй запустить видео чуть позже.")
        return False
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="ignore")
        print("[AGNES] HTTP error:", error.code, details[:1000])
        if error.code in (402, 403):
            message = "Agnes отклонила запрос. Проверь доступность модели и баланс/лимиты API-аккаунта."
        elif error.code == 429:
            message = "Сервис генерации перегружен или достигнут лимит. Попробуй немного позже."
        elif error.code in (503, 502, 504):
            message = "Очередь генерации видео сейчас перегружена. Попробуй ещё раз позже."
        else:
            message = f"Не получилось создать видео (ошибка Agnes {error.code}). Попробуй позже."
        send_message(chat_id, message)
        return False
    except Exception as error:
        print("[AGNES] Video generation error:", repr(error))
        send_message(chat_id, "Не получилось создать видео. Попробуй изменить описание или повторить позже.")
        return False

def start_video_generation(chat_id, prompt, image_data=None):
    """Запускает длительную генерацию в фоне, чтобы бот продолжал принимать сообщения."""
    if not AGNES_API_KEY:
        send_message(chat_id, "Видео пока не подключено: добавь AGNES_API_KEY в Railway Variables.")
        return
    with active_video_jobs_lock:
        if chat_id in active_video_jobs:
            send_message(chat_id, "Сэр, одно видео уже создаётся. Дождись результата и запускай следующее.")
            return
        active_video_jobs.add(chat_id)

    def worker():
        try:
            _generate_agnes_video(chat_id, prompt, image_data)
        finally:
            with active_video_jobs_lock:
                active_video_jobs.discard(chat_id)

    send_message(chat_id, "🎬 Принял. Создаю видео, это может занять несколько минут.")
    threading.Thread(target=worker, daemon=True, name=f"vortex-video-{chat_id}").start()


def detect_intent(text):
    """Распознаёт намерение пользователя по обычной русской формулировке."""
    value = text.lower().strip().replace("ё", "е")

    weather_words = re.search(r"\b(?:погод\w*|температур\w*|дожд\w*|снег\w*|ветер\w*)\b", value)
    if weather_words:
        return "weather"

    if is_video_request(value):
        return "video"

    youtube_action = re.search(r"\b(?:найди|найти|поищи|поиск|покажи|включи|дай|дайте|скинь|пришли|отправь)\b", value)
    youtube_subject = re.search(r"\b(?:youtube|ютуб|канал\w*|ютубер\w*|блогер\w*|видео|ролик\w*|стрим\w*|трансляц\w*|эфир)\b", value)
    # Голосовое распознавание иногда теряет слово «YouTube», поэтому
    # фраза «дай ссылку на канал Булкина» тоже считается поиском канала.
    channel_link_request = (
        re.search(r"\b(?:ссылк\w*|канал\w*)\b", value)
        and re.search(r"\b(?:канал\w*|блогер\w*|ютубер\w*)\b", value)
        and youtube_action
    )
    if youtube_action and youtube_subject or channel_link_request:
        return "youtube"

    presentation_patterns = (
        r"\b(?:презентац\w*|слайд\w*)\b",
        r"\b(?:сделай|создай|подготовь|составь)\b.*\b(?:powerpoint|pptx)\b"
    )
    if any(re.search(pattern, value) for pattern in presentation_patterns):
        return "presentation"

    # Не требуем одну конкретную фразу: «сделай мне фотку BMW»,
    # «хочу изображение…», «нарисуй…» должны вести в генератор.
    image_action = r"(?:нарис\w*|изобраз\w*|сгенериру\w*|созда\w*|сдела\w*|подготов\w*|сотвор\w*)"
    image_object = r"(?:картин\w*|изображен\w*|фото\w*|фотограф\w*|рисунок\w*|иллюстрац\w*)"
    image_patterns = (
        rf"\b{image_action}\b.*\b{image_object}\b",
        rf"\b{image_object}\b.*\b{image_action}\b",
        r"\b(?:нарис\w*|изобраз\w*|сгенериру\w*|созда\w*)\b",
        r"\b(?:хочу|нужна|нужно|сделай)\b.*\b(?:картин\w*|изображен\w*|фото\w*|фотограф\w*)\b",
        r"\b(?:генерац\w*|создан\w*)\b.*\b(?:картин\w*|изображен\w*|фото\w*)\b",
        # «Сделай BMW ночью», «сделай машину у моря» и похожие запросы.
        r"\b(?:сделай|создай|нарисуй|изобрази|сгенерируй)\b.*\b(?:bmw|бмв|mercedes|мерседес|audi|ауди|машин\w*|автомобил\w*|мотоцикл\w*|кот\w*|собак\w*|человек\w*|робот\w*)\b"
    )
    if any(re.search(pattern, value) for pattern in image_patterns):
        return "image"

    ideas_words = (
        "идеи для", "придумай идеи", "дай идеи", "идеи контента",
        "идеи постов", "контент-план", "контент план"
    )
    if any(word in value for word in ideas_words):
        return "ideas"

    post_words = (
        "напиши пост", "создай пост", "сделай пост", "пост для",
        "напиши реклам", "рекламный текст", "текст объявления",
        "описание товара", "напиши описание", "составь объявление"
    )
    if any(word in value for word in post_words):
        return "post"

    return "chat"


def handle_message(message):
    chat_id = message["chat"]["id"]
    user_record = get_user(chat_id)
    user_record["last_active"] = datetime.now(timezone.utc).isoformat()
    save_users()

    if message.get("successful_payment"):
        activate_premium(message)
        return

    # Видеокружки обрабатываются отдельно: кадры + распознавание речи + перевод.
    if message.get("video_note"):
        handle_video_note(message)
        return

    # Фото можно оживить: если в подписи просят видео, отправляем его в Agnes.
    if message.get("photo"):
        photos = message.get("photo", [])
        if not photos:
            send_message(chat_id, "Не удалось получить фотографию.")
            return
        selected_photo = max(photos, key=lambda item: item.get("width", 0) * item.get("height", 0))
        caption = message.get("caption", "").strip()
        try:
            image_data = download_telegram_file(selected_photo["file_id"])
            save_last_image(chat_id, image_data)
        except Exception as error:
            print("Photo download/save error:", repr(error))
            send_message(chat_id, "Не получилось загрузить фото. Отправь его ещё раз.")
            return
        if caption and is_video_request(caption):
            if not can_use_ai(chat_id):
                return
            prompt = clean_video_prompt(caption)
            if not prompt or prompt.lower() in ("оживи", "сделай видео", "создай видео"):
                prompt = "Animate the uploaded image with natural realistic movement, preserving the original subject and composition."
            start_video_generation(chat_id, prompt, image_data)
        elif caption:
            handle_photo_edit(message)
        else:
            send_message(chat_id, "Фото сохранил. Если хочешь оживить его, напиши: «Оживи это фото, пусть человек улыбнётся и повернёт голову».")
        return

    text = message.get("text", "").strip()
    is_voice = bool(message.get("voice"))

    if is_voice:
        total_started = time.perf_counter()
        if not can_use_ai(chat_id):
            return
        recognized_text = transcribe_voice(message["voice"]["file_id"])
        if not recognized_text:
            send_message(chat_id, "❌ Не удалось распознать голосовое. Попробуй отправить ещё раз.")
            return
        text = recognized_text
        print("[VOICE] Recognized:", text)

    if not text:
        return

    command = text.split()[0].split("@")[0].lower()

    if command == "/stats":
        sender_id = str(message.get("from", {}).get("id", ""))
        if not OWNER_ID or sender_id != OWNER_ID:
            send_message(chat_id, "⛔ Эта команда доступна только владельцу VORTEX.")
            return

        now = datetime.now(timezone.utc)
        since = now - timedelta(hours=24)
        all_users = list(users.values())
        active_24h = sum(1 for item in all_users
                         if (parse_date(item.get("last_active")) or datetime.min.replace(tzinfo=timezone.utc)) >= since)
        new_24h = sum(1 for item in all_users
                      if (parse_date(item.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc)) >= since)
        premium_now = sum(1 for item in all_users
                          if (parse_date(item.get("paid_until")) or datetime.min.replace(tzinfo=timezone.utc)) > now)
        requests_total = sum(int(item.get("total_requests", 0) or 0) for item in all_users)
        payments_total = sum(len(item.get("payment_charges", []) or []) for item in all_users)
        old_without_dates = sum(1 for item in all_users if not item.get("created_at"))

        stats_text = (
            "📊 СТАТИСТИКА VORTEX\n\n"
            f"👥 Всего пользователей: {len(all_users)}\n"
            f"🟢 Активны за 24 часа: {active_24h}\n"
            f"🆕 Новых за 24 часа: {new_24h}\n"
            f"💎 Активных Premium: {premium_now}\n"
            f"🤖 Запросов после установки статистики: {requests_total}\n"
            f"💳 Сохранённых успешных платежей: {payments_total}\n\n"
            f"ℹ️ Старых аккаунтов без даты регистрации: {old_without_dates}\n"
            "Старые пользователи включены в общее количество. Исторические даты и запросы, "
            "которых нет в базе, задним числом не восстанавливаются."
        )
        send_message(chat_id, stats_text)
        return

    # Перевод последнего кружка отдельной командой после его отправки.
    if (chat_id in last_video_transcripts and
            re.search(r"(?i)\b(?:переведи|перевод|translate)\b", text)):
        target_match = re.search(
            r"(?i)(?:на|to)\s+([а-яa-zё-]+(?:\s+[а-яa-zё-]+)?)", text
        )
        target_language = target_match.group(1).strip() if target_match else "английский"
        send_message(chat_id, f"Сэр, перевожу последний кружок на {target_language}...")
        translated = ask_ai(
            chat_id,
            "Переведи следующий распознанный текст полностью на " + target_language +
            ". Сохрани смысл, имена и тон. Выведи только перевод, без пояснений.\n\n" +
            last_video_transcripts[chat_id],
            max_tokens=TEXT_MAX_TOKENS
        )
        send_message(chat_id, translated)
        audio_data = text_to_speech(translated)
        if audio_data:
            send_voice(chat_id, audio_data, "Перевод последнего кружка, сэр")
        count_request(chat_id)
        return

    if command in ("/battleship", "/морскойбой", "/морской_бой") or text.lower() in ("🎮 морской бой", "морской бой", "сыграем в морской бой"):
        start_battleship(chat_id)
        return

    if command == "/start":
        user_states.pop(chat_id, None)
        get_user(chat_id)

        welcome_text = (
            "⚡ ДОБРО ПОЖАЛОВАТЬ В VORTEX\n\n"
            "Твой личный ИИ-помощник. Просто напиши сообщение или отправь фото, "
            "голосовое либо видеокружок. Никаких сложных команд не нужно.\n\n"
            "✦ Отвечаю на вопросы и помогаю с идеями\n"
            "✦ Создаю тексты, посты и презентации\n"
            "✦ Генерирую и редактирую изображения\n"
            "✦ Создаю видео и оживляю фотографии (тестовый режим)\n"
            "✦ Работаю с голосовыми и видеокружками\n"
            "✦ Ищу информацию и видео в интернете\n\n"
            "🎁 Первые 15 запросов бесплатно.\n"
            "💎 Затем VORTEX PREMIUM: 99 ₽ за 30 дней.\n\n"
            "Начни с любого вопроса. VORTEX уже на связи."
        )

        # Приветственная картинка лежит рядом с main.py в Railway.
        welcome_image_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "vortex_welcome.jpeg"
        )

        try:
            with open(welcome_image_path, "rb") as image_file:
                send_photo(chat_id, image_file.read(), welcome_text)
        except Exception as error:
            print("[START] Welcome photo error:", repr(error))
            # Если файл не загрузился, бот всё равно отвечает обычным текстом.
            send_message(chat_id, welcome_text)
        return

    if command == "/terms":
        send_message(chat_id,
            "📄 Условия VORTEX PREMIUM\n\n"
            "1. Premium предоставляет доступ к функциям VORTEX на 30 дней.\n"
            f"2. Стоимость: {RUB_PRICE} ₽ за 30 дней.\n"
            "3. Доступ активируется после подтверждения успешного платежа Telegram.\n"
            "4. Подписка не продлевается автоматически.\n"
            "5. Для продления необходимо совершить новый платёж.\n"
            "6. По вопросам оплаты используй /paysupport.")
        return

    if command == "/paysupport":
        send_message(chat_id,
            "🛟 Поддержка VORTEX\n\n"
            "Если возникла проблема с оплатой, напиши владельцу бота "
            "через контакт, указанный в канале @VORTEX_RELAX.\n\n"
            "Сохрани чек Telegram, он поможет проверить платёж.")
        return

    if command == "/cancel":
        user_states.pop(chat_id, None)
        send_message(chat_id, "Хорошо, отменил последнее действие. Можем начать заново.")
        return

    if command in ("/buy", "/premium"):
        payment_message(chat_id)
        return

    if command in ("/profile", "/me"):
        user = get_user(chat_id)
        access = check_access(chat_id)
        if access == "owner":
            status = "Статус: 👑 Владелец VORTEX, безлимитный бесплатный доступ"
        elif access == "free":
            status = f"Бесплатные запросы: {user['requests']}/{FREE_REQUESTS}"
        elif access == "trial":
            trial_end = parse_date(user.get("trial_until"))
            status = f"Статус: бесплатный доступ до {trial_end.strftime('%d.%m.%Y')} UTC"
        elif access == "paid":
            paid_end = parse_date(user.get("paid_until"))
            status = f"Статус: 💎 PREMIUM до {paid_end.strftime('%d.%m.%Y %H:%M')} UTC"
        elif access == "expired":
            status = "Статус: доступ закончился"
        else:
            status = "Статус: бесплатный лимит закончился, требуется Premium"
        send_message(chat_id,
            f"👤 Твой профиль\nID: {chat_id}\n\n{status}\n\n"
            f"💎 Premium: {RUB_PRICE} ₽ / 30 дней")
        return

    # Совместимость со старыми текстовыми командами меню.
    lowered = text.lower()
    if text == "💎 Купить Premium":
        payment_message(chat_id)
        return
    if text == "👤 Мой профиль":
        user = get_user(chat_id)
        access = check_access(chat_id)
        status = f"Запросы: {user['requests']}/{FREE_REQUESTS}" if access == "free" else f"Статус доступа: {access}"
        send_message(chat_id, f"👤 Твой профиль\n\n{status}\n💎 Premium: {STARS_PRICE} Stars / 30 дней")
        return
    if text == "✨ Возможности":
        send_message(chat_id,
            "Я умею общаться, создавать посты, придумывать идеи, искать на YouTube, генерировать изображения и видео, "
            "оживлять фотографии, редактировать фото и создавать презентации PowerPoint. "
            "Просто напиши задачу обычными словами.")
        return

    # Если пользователь просит изменить последнее созданное фото, используем его без повторной отправки.
    if is_image_edit_request(text) and load_last_image(chat_id):
        if handle_last_image_edit(chat_id, text):
            return

    # Старые незавершённые сценарии не должны перехватывать новые сообщения.
    user_states.pop(chat_id, None)

    if not can_use_ai(chat_id):
        return

    # Формат входа не должен менять тип результата: голосовая команда может
    # запускать создание файла, поста, изображения или поиск ссылки.
    detected_intent = detect_intent(text)
    intent = detected_intent

    if intent == "video":
        prompt = clean_video_prompt(text)
        last_image = load_last_image(chat_id)
        wants_image_animation = bool(re.search(
            r"(?i)(?:\b(?:оживи|анимируй|последнее\s+фото|это\s+фото)\b|"
            r"\bиз\s+(?:этого\s+)?(?:фото|фотографии|картинки|изображения)\b|"
            r"\bиз\s+него\s+видео\b)", text
        ))
        if wants_image_animation and not last_image:
            send_message(chat_id, "Сначала отправь фотографию, а потом напиши, как её оживить.")
            return
        if not prompt or prompt.lower() in ("видео", "ролик", "клип", "создай видео", "сделай видео"):
            send_message(chat_id, "Опиши, что должно происходить в видео. Например: «Создай видео, как чёрный Lamborghini едет по ночному Дубаю».")
            return
        if not can_use_ai(chat_id):
            return
        start_video_generation(chat_id, prompt, last_image if wants_image_animation else None)
        return

    if intent == "weather":
        handle_weather_request(chat_id, text, is_voice=is_voice)
        count_request(chat_id)
        return

    if intent == "youtube":
        # Ссылка всегда отправляется отдельным текстовым сообщением,
        # даже если запрос пришёл голосовым сообщением.
        handle_youtube_search(chat_id, text)
        count_request(chat_id)
        return

    if intent == "presentation":
        send_message(chat_id, "Понял. Собираю презентацию: готовлю содержание, иллюстрации и оформляю слайды. Это может занять несколько минут.")
        presentation_data = build_presentation(chat_id, text)
        if not presentation_data:
            send_message(chat_id, "Не получилось собрать презентацию. Проверь, что в Railway установлена библиотека python-pptx, а Cloudflare и Groq доступны.")
            return
        try:
            send_document(chat_id, presentation_data, "VORTEX_presentation.pptx", "Готово. Презентация PowerPoint с иллюстрациями.")
            update_long_term_memory(chat_id, text, "Пользователь запросил и получил презентацию PowerPoint.", "presentation")
            count_request(chat_id)
        except Exception as error:
            print("Presentation send error:", error)
            send_message(chat_id, "Презентация создана, но Telegram не смог отправить файл.")
        return

    if intent == "image":
        if not CF_ACCOUNT_ID or not CF_API_TOKEN:
            send_message(chat_id, "❌ Генерация пока не настроена. Проверь переменные Cloudflare в Railway.")
            return
        if len(text) > 2048:
            send_message(chat_id, "❌ Описание слишком длинное. Максимум 2048 символов.")
            return
        prompt = re.sub(
            r"(?i)^\s*(?:пожалуйста[, ]*)?(?:нарисуй(?:\s+мне)?|нарисовать|изобрази(?:\s+мне)?|"
            r"создай(?:\s+мне)?(?:\s+(?:картинку|изображение|фото))?|"
            r"сгенерируй(?:\s+мне)?(?:\s+(?:картинку|изображение|фото))?|"
            r"сделай(?:\s+мне)?(?:\s+(?:картинку|изображение|фото))?|"
            r"хочу(?:\s+)?(?:картинку|изображение|фото))\s*[:,\-]?\s*",
            "", text
        ).strip() or text
        send_message(chat_id, "🎨 Понял. Продумываю сцену и создаю изображение...")
        image_data = generate_image(prompt)
        if not image_data:
            send_message(chat_id, "❌ Не удалось создать изображение. Возможно, временно недоступен Cloudflare или закончилась квота. Попробуй позже.")
            return
        try:
            save_last_image(chat_id, image_data)
            send_photo(chat_id, image_data, "Создано с помощью VORTEX")
            update_long_term_memory(chat_id, text, "VORTEX создал изображение по запросу пользователя.", "image_generation")
            count_request(chat_id)
        except Exception as error:
            print("Telegram sendPhoto error:", error)
            send_message(chat_id, "Изображение создано, но Telegram не смог его отправить. Попробуй ещё раз.")
        return

    if intent == "post":
        send_message(chat_id, "✍️ Понял. Подготовлю готовый пост...")
        prompt = (
            "Создай готовый качественный пост по запросу 


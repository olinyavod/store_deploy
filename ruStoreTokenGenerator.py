import sys
import base64
import datetime
import json
from typing import Optional, Tuple

# Убедитесь, что у вас установлен модуль cryptography: pip install cryptography
try:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    from cryptography.hazmat.backends import default_backend
except ImportError:
    print("Ошибка: Модуль 'cryptography' не найден.")
    print("Пожалуйста, установите его с помощью команды: pip install cryptography")
    sys.exit(1)


def generate_signature(key_id: str, private_key_content: str) -> str:
    """
    Генерирует JSON-строку, содержащую подпись, timestamp и keyId,
    используя библиотеку cryptography.
    """
    
    # 1. Подготовка приватного ключа
    # Библиотека cryptography ожидает ключ в формате PEM (с заголовками BEGIN/END)
    # и с переносами строк. Мы должны добавить их обратно.
    
    # Декодируем Base64 и добавляем стандартные PEM-заголовки
    try:
        # Ваш ключ, вероятно, находится в DER-формате (PKCS#8), 
        # кодированном в Base64. Мы декодируем его и предполагаем, 
        # что он может быть импортирован как PEM. 
        # (Обычно для ключей из RuStore требуется именно такой формат).
        
        # Сначала декодируем Base64
        key_der = base64.b64decode(private_key_content)

        # Поскольку load_pem_private_key ожидает PEM, 
        # а у вас, похоже, только содержимое Base64, 
        # нам нужно обернуть его в PEM-формат.
        # Однако, если ваш ключ *не* PKCS#8, это может потребовать корректировки.
        
        # Если ключ действительно в PKCS#8 DER-формате, 
        # самый простой способ для cryptography — 
        # это преобразовать его в PEM-формат с заголовками. 
        # В данном случае, мы предполагаем, что ключ PKCS#8,
        # который закодирован в Base64.
        
        # Для простоты, мы будем использовать метод, который читает 
        # DER-ключ напрямую, но cryptography не имеет 
        # прямого метода load_der_private_key для всех форматов 
        # (в отличие от load_pem_private_key).
        # Если ключ действительно PEM-совместим (как B64-кодировка), 
        # нам нужно создать корректный PEM-блок.

        pem_key = (
            "-----BEGIN PRIVATE KEY-----\n"
            + private_key_content
            + "\n-----END PRIVATE KEY-----"
        ).encode('utf-8')
        
        private_key = load_pem_private_key(pem_key, password=None, backend=default_backend())

    except Exception as e:
        raise ValueError(f"Не удалось импортировать приватный ключ. Проверьте формат. Ошибка: {e}")


    # 2. Подготовка сообщения и Timestamp
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    message_to_sign = key_id + timestamp
    message_bytes = message_to_sign.encode('utf-8')
    print(f"Сообщение для подписи: {message_to_sign}")


    # 3. Хеширование и подпись (RSASSA-PKCS1-v1_5 с SHA-512)
    
    # Создание подписи: подпись по стандарту PKCS#1 v1.5 с хешем SHA-512
    # Используем новый API библиотеки cryptography
    signature_bytes = private_key.sign(
        message_bytes,
        padding.PKCS1v15(),
        hashes.SHA512()
    )
    
    # 4. Кодирование подписи
    signature_value = base64.b64encode(signature_bytes).decode('utf-8')

    # 5. Формирование конечного JSON
    signature_data = {
        "keyId": key_id,
        "timestamp": timestamp,
        "signature": signature_value
    }

    return json.dumps(signature_data, indent=2)

def main():
    """
    Основная функция для обработки аргументов командной строки (сохранена логика из оригинала).
    """
    if len(sys.argv) < 3:
        # Внимание: здесь мы оставили старую логику аргументов, но 
        # для реальных проектов лучше использовать argparse (как в предыдущих ответах).
        print("Обязательные параметры: keyId - id ключа, privateKey - приватный ключ\nПример: python ruStoreTokenGenerator.py 354751 MIIEvgIBADANBgkqhkiG9w0BAQEFAASCBKgwggSkAgEAAoIBAQClnpt+5Ndcz/GBz5cXL0Z5u/nowqXWv+KwyQijSLClgar/r1jy2bnTAnvBssTOqQN...")
    else:
        key_id = sys.argv[1]
        private_key_content = sys.argv[2]
        
        try:
            print(generate_signature(key_id, private_key_content))
        except ValueError as e:
            print(f"\n[ОШИБКА] {e}", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            print(f"\n[НЕИЗВЕСТНАЯ ОШИБКА] Произошла непредвиденная ошибка: {e}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
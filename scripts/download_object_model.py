"""Fetch the official YOLO11n weights once, with a pinned hash."""
import hashlib
from pathlib import Path
import urllib.request

DESTINATION = Path(__file__).resolve().parents[1] / 'models/yolo11n.pt'
URL = 'https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt'
SHA256 = '0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1'


def checksum(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def main():
    if DESTINATION.is_file() and checksum(DESTINATION) == SHA256:
        print('YOLO11n is ready (SHA256 verified).')
        return
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    temporary = DESTINATION.with_suffix('.pt.part')
    print('Downloading official YOLO11n checkpoint (5.4 MB)…', flush=True)
    try:
        with urllib.request.urlopen(URL, timeout=120) as response, temporary.open('wb') as file:
            while chunk := response.read(1024 * 1024):
                file.write(chunk)
        if checksum(temporary) != SHA256:
            raise ValueError('Checkpoint checksum mismatch; existing model was not replaced')
        temporary.replace(DESTINATION)
    finally:
        temporary.unlink(missing_ok=True)
    print('YOLO11n is ready (SHA256 verified).')


if __name__ == '__main__':
    main()

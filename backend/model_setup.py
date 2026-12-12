"""Optional Windows CPU inference. Pin the model and engine, verify before use."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

HOME=Path(__file__).parent.resolve()/".models"
WEIGHTS=HOME/"checked.gguf"
SERVER=HOME/"llama"/"llama-server.exe"
MODEL_URL="https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q8_0.gguf?download=true"
ENGINE_URL="https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-win-cpu-x64.zip"
MODEL_HASH="9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031"
ENGINE_HASH="5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef"
SIZE=639446688
CHUNK=16*1024*1024


def digest(path):
    if path.exists():
        with path.open("rb") as f:
            return file_digest(f,"sha256").hexdigest()
    return None


def download(url,path,*options):
    subprocess.run(["curl.exe","-fsSL","--retry","2","--max-time","150",*options,"-o",str(path),url],check=True)


def chunk(start):
    end=min(SIZE,start+CHUNK)-1
    target=HOME/("part-"+str(start))
    size=end-start+1
    if not target.is_file() or target.stat().st_size != size:
        download(MODEL_URL,target,"--range",f"{start}-{end}","--max-filesize",str(size))
    if target.stat().st_size!=size:
        raise ValueError(f"Incomplete chunk {start}")
    return target


def install():
    HOME.mkdir(exist_ok=True)
    archive=HOME/"llama.zip"
    if digest(archive)!=ENGINE_HASH:
        download(ENGINE_URL,archive)
    if digest(archive)!=ENGINE_HASH:
        raise ValueError("Invalid llama.cpp SHA-256")
    with zipfile.ZipFile(archive) as z:
        z.extractall(SERVER.parent)
    if digest(WEIGHTS)!=MODEL_HASH:
        initial=0
        if "--continue" in sys.argv and WEIGHTS.exists():
            initial=WEIGHTS.stat().st_size//CHUNK*CHUNK
        with ThreadPoolExecutor(4) as pool:
            chunks=list(pool.map(chunk,range(initial,SIZE,CHUNK)))
        temp=HOME/"verified.tmp"
        with temp.open("wb") as out:
            if initial:
                with WEIGHTS.open("rb") as previous:
                    for _ in range(initial//CHUNK):
                        out.write(previous.read(CHUNK))
            for part in chunks:
                with part.open("rb") as f: shutil.copyfileobj(f,out)
        if digest(temp)!=MODEL_HASH:
            raise ValueError("Model checksum failed. Run without --continue.")
        temp.replace(WEIGHTS)
        for part in chunks: part.unlink()
    print("Qwen3 and llama.cpp verified")


if __name__=="__main__":
    install()

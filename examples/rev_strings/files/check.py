import base64
SECRET = "ZmxhZ3tzdHIxbmdzX3IzdmVhbHNfczNjcjN0c30="
def check(x):
    return x == base64.b64decode(SECRET).decode()
if __name__ == "__main__":
    print("enter password")

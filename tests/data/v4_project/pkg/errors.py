from contextlib import suppress


def load(path, strict=False):
    try:
        if strict:
            raise ValueError("bad path")
        return open(path)
    except ValueError:
        return None


def check(x):
    if x < 0:
        raise ValueError("negative")
    return x


def quiet(x):
    with suppress(KeyError):
        raise KeyError("missing")
    return x

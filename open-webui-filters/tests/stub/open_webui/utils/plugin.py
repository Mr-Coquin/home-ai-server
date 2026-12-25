MODS = {}


async def get_function_module_from_cache(request, fid, **k):
    if fid not in MODS:
        raise Exception("нет функции")
    return MODS[fid], None, None

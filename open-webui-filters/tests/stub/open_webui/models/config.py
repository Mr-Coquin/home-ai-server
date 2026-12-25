class Config:
    data = {"openai.api_base_urls": ["http://127.0.0.1:18080/v1", "http://127.0.0.1:18081/v1"], "openai.api_keys": ["k0", "k1"]}

    @staticmethod
    async def get_many(*k):
        return {x: Config.data.get(x) for x in k}

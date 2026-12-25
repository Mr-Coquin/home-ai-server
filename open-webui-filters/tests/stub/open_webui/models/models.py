class M:
    params = {"system": "Сегодня {{CURRENT_DATE}}. Ты помощник.", "temperature": 0.3}


class Models:
    @staticmethod
    async def get_model_by_id(id):
        return M() if id else None

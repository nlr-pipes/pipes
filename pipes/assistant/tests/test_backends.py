from unittest.mock import patch

from django.test import TestCase, override_settings


class BackendFactoryTest(TestCase):

    @override_settings(
        PIPES_ASSISTANT_BACKEND='AZURE_OPENAI',
        AZURE_OPENAI_ENDPOINT='https://fake.openai.azure.com/',
        AZURE_OPENAI_API_KEY='fake-key',
        AZURE_OPENAI_DEPLOYMENT_NAME='gpt-4o',
        AZURE_OPENAI_API_VERSION='2024-02-01',
    )
    def test_azure_openai_backend_returns_llm(self):
        from pipes.assistant.backends.factory import get_llm_for_backend
        llm = get_llm_for_backend('AZURE_OPENAI')
        # AzureChatOpenAI is a BaseChatModel subclass
        from langchain_core.language_models import BaseChatModel
        self.assertIsInstance(llm, BaseChatModel)

    def test_unknown_backend_raises(self):
        from pipes.assistant.backends.factory import get_llm_for_backend
        with self.assertRaises(ValueError):
            get_llm_for_backend('UNKNOWN_BACKEND')

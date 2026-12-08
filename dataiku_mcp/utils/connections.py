# Copyright 2026 Dataiku SAS
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Connection discovery and filter definitions shared across instance types."""

from typing import Annotated, Callable, Literal

from pydantic import Field


_CONNECTION_TYPES_BY_CATEGORY = {
    "object_storage": ["EC2", "GCS", "Azure", "HDFS"],
    "local_server": ["Filesystem", "FTP", "SSH"],
    "sql_dbs": [
        "Snowflake",
        "BigQuery",
        "Redshift",
        "Synapse",
        "Athena",
        "Databricks",
        "DatabricksLakebase",
        "FabricWarehouse",
        "PostgreSQL",
        "MySQL",
        "SQLServer",
        "Oracle",
        "Teradata",
        "Vertica",
        "Greenplum",
        "Trino",
        "JDBC",
        "AlloyDB",
        "SAPHANA",
        "Netezza",
        "Denodo",
        "ClickHouse",
        "H2",
        "hiveserver2",
        "impala",
        "KDBPlus",
    ],
    "nosql_search": ["MongoDB", "ElasticSearch", "Cassandra", "DynamoDB"],
    "vector_stores": ["AzureAISearch", "Pinecone", "MilvusRemote"],
    "llm_providers": [
        "OpenAI",
        "AzureOpenAI",
        "AzureLLM",
        "Bedrock",
        "VertexAILLM",
        "SnowflakeCortex",
        "MistralAI",
        "Anthropic",
        "Cohere",
        "SageMaker-GenericLLM",
        "CustomLLM",
        "AzureAIFoundry",
        "HuggingFaceLocal",
        "NVIDIA-NIM",
        "StabilityAI",
        "DatabricksLLM",
        "LLMRouting",
    ],
    "external_ml_model_providers": [
        "SageMaker",
        "VertexAIModelDeployment",
        "DatabricksModelDeployment",
        "AzureML",
    ],
    "agent_providers": [
        "BedrockAgents",
        "DatabricksAgents",
        "MicrosoftFoundryAgents",
        "MicrosoftCopilotStudio",
        "N8N",
        "RemoteDSSNode",
        "Salesforce",
        "SnowflakeAgents",
    ],
    "other": [
        "RemoteMCP",
        "iceberg",
        "SharePointOnline",
        "TreasureData",
        "Kafka",
        "SQS",
        "Twitter",
        "ServiceNow",
        "SystemOne",
        "OpenAPI",
    ],
}
KNOWN_CONNECTION_TYPES = [
    connection_type
    for connection_types in _CONNECTION_TYPES_BY_CATEGORY.values()
    for connection_type in connection_types
]
ConnectionCategory = Literal[
    "all",
    "object_storage",
    "local_server",
    "sql_dbs",
    "nosql_search",
    "vector_stores",
    "llm_providers",
    "external_ml_model_providers",
    "agent_providers",
    "other",
]

ConnectionTypeFilter = Annotated[
    str,
    Field(
        description="One Dataiku connection type. Mutually exclusive with connection_category."
    ),
]
ConnectionCategoryFilter = Annotated[
    ConnectionCategory,
    Field(description="Connection family. Mutually exclusive with connection_type."),
]

_CONNECTION_CATEGORIES_BY_TYPE = {
    connection_type: category
    for category, connection_types in _CONNECTION_TYPES_BY_CATEGORY.items()
    for connection_type in connection_types
}


def connection_types_to_query(
    connection_type: str, connection_category: ConnectionCategory
) -> list[str]:
    if connection_type != "all" and connection_category != "all":
        raise ValueError(
            "Provide only one of 'connection_type' or 'connection_category', not both"
        )
    if connection_type != "all":
        return [connection_type]
    if connection_category != "all":
        return _CONNECTION_TYPES_BY_CATEGORY[connection_category]
    return KNOWN_CONNECTION_TYPES


def discover_connections(
    list_names: Callable[[str], list[str]], connection_types: list[str]
) -> list[dict[str, str | None]]:
    connections = {}
    for connection_type in connection_types:
        category = _CONNECTION_CATEGORIES_BY_TYPE.get(connection_type)
        for name in list_names(connection_type):
            connections.setdefault(
                name, {"name": name, "type": connection_type, "category": category}
            )
    return list(connections.values())

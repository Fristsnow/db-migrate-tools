from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(min_length=1)]
Keys = Annotated[list[Name], Field(min_length=1)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class TransformConfig(Model):
    name: Name = Field(
        description="已注册的字段转换器。uuid4 按记录和目标字段独立生成并持久化 UUIDv4。",
        examples=["trim", "uuid4"],
    )
    params: dict[str, Any] = Field(default_factory=dict)


class FieldMapping(Model):
    source: Name | None = None
    sources: Keys | None = None
    constant: Any = None
    target: Name
    required: bool = False
    default: Any = None
    dictionary: dict[str, Any] | None = None
    dictionary_file: Name | None = None
    on_unmapped: Literal["error", "default", "keep"] = "error"
    transforms: list[TransformConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_mapping(self):
        if (
            sum((self.source is not None, bool(self.sources), "constant" in self.model_fields_set))
            != 1
        ):
            raise ValueError("source、sources、constant 必须且只能配置一个")
        if self.dictionary is not None and self.dictionary_file:
            raise ValueError("dictionary 与 dictionary_file 互斥")
        if self.on_unmapped == "default" and "default" not in self.model_fields_set:
            raise ValueError("缺少 default")
        return self

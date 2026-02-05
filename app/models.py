from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import String, Integer, JSON, Float, Text, ForeignKey, Index

class Base(DeclarativeBase):
    pass

class KV(Base):
    __tablename__ = "kv"
    k: Mapped[str] = mapped_column(String, primary_key=True)
    v: Mapped[str] = mapped_column(String, nullable=False)

class Call(Base):
    __tablename__ = "calls"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    audio_s3_key: Mapped[str] = mapped_column(String, nullable=False)
    audio_sha256: Mapped[str] = mapped_column(String, nullable=False, index=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)

    transcript_json: Mapped[dict] = mapped_column(JSON, default=dict)

class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    call_id: Mapped[str] = mapped_column(String, ForeignKey("calls.id"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    start_char: Mapped[int] = mapped_column(Integer)
    end_char: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)

Index("ix_chunks_call_idx", Chunk.call_id, Chunk.idx)

from itertools import count
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from demo_api import __version__
from demo_api.config import Settings, get_settings

app = FastAPI(title="demo-api", version=__version__)

SettingsDep = Annotated[Settings, Depends(get_settings)]


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    done: bool = False


class Item(ItemIn):
    id: int


# In-memory store: fine for a demo, swap for a database when the app grows.
_items: dict[int, Item] = {}
_ids = count(1)


@app.get("/health")
def health(settings: SettingsDep) -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, "environment": settings.environment}


@app.get("/")
def root(settings: SettingsDep) -> dict[str, str]:
    return {"message": f"{settings.greeting} from {settings.app_name} v{__version__}"}


@app.get("/hello/{name}")
def hello(name: str, settings: SettingsDep) -> dict[str, str]:
    return {"message": f"{settings.greeting}, {name}!"}


@app.get("/items")
def list_items() -> list[Item]:
    return list(_items.values())


@app.post("/items", status_code=201)
def create_item(item: ItemIn) -> Item:
    new = Item(id=next(_ids), **item.model_dump())
    _items[new.id] = new
    return new


@app.get("/items/{item_id}")
def get_item(item_id: int) -> Item:
    if item_id not in _items:
        raise HTTPException(status_code=404, detail="Item not found")
    return _items[item_id]


@app.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int) -> None:
    if _items.pop(item_id, None) is None:
        raise HTTPException(status_code=404, detail="Item not found")

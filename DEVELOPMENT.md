
# Web

### Setup Environment

Prerequisites
 - Docker
 - Docker Compose


Build docker image,

```bash
$ docker compose build
```

Run docker compose,

```bash
$ docker compose up
```


Then visit [`http://127.0.0.1:8000`](http://127.0.0.1:8000)

### Create Superuser

Enter into `app` container and create a superuser,

```bash
$ docker compose exec app bash

$ python manage.py createsuperuser
```


### Docs Admin

Visit [`http://127.0.0.1:8000/docsadmin/`](http://127.0.0.1:8000/docsadmin/)


### Django Admin

Visit [`http://127.0.0.1:8000/admin/`](http://127.0.0.1:8000/admin/)


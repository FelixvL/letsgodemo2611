import uuid
from datetime import datetime

from flask import Flask, abort, flash, redirect, render_template, request, url_for

import opslag

app = Flask(__name__)
# Alleen nodig voor de meldingen (flash); vervang dit als de app ooit online komt.
app.secret_key = "dev-alleen-lokaal"


@app.template_filter("euro")
def euro(bedrag):
    return "€ " + f"{bedrag:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@app.template_filter("datumtijd")
def datumtijd(iso):
    return datetime.fromisoformat(iso).strftime("%d-%m-%Y %H:%M")


def zoek_product(producten, product_id):
    for product in producten:
        if product["id"] == product_id:
            return product
    abort(404)


def lees_formulier(form):
    """Controleer het productformulier. Geeft (gegevens, fouten) terug."""
    fouten = []
    naam = form.get("naam", "").strip()
    if not naam:
        fouten.append("Naam is verplicht.")

    def geheel(veld, label):
        try:
            waarde = int(form.get(veld, "").strip() or 0)
        except ValueError:
            fouten.append(f"{label} moet een geheel getal zijn.")
            return 0
        if waarde < 0:
            fouten.append(f"{label} mag niet negatief zijn.")
        return waarde

    try:
        prijs = float(form.get("prijs", "").strip().replace(",", ".") or 0)
        if prijs < 0:
            fouten.append("Prijs mag niet negatief zijn.")
    except ValueError:
        fouten.append("Prijs moet een getal zijn.")
        prijs = 0.0

    gegevens = {
        "naam": naam,
        "categorie": form.get("categorie", "").strip(),
        "aantal": geheel("aantal", "Aantal"),
        "minimum": geheel("minimum", "Minimale voorraad"),
        "prijs": round(prijs, 2),
    }
    return gegevens, fouten


def log_mutatie(product, soort, aantal, opmerking=""):
    mutaties = opslag.laad("mutaties")
    mutaties.append({
        "tijd": datetime.now().isoformat(timespec="seconds"),
        "product_id": product["id"],
        "product": product["naam"],
        "soort": soort,
        "aantal": aantal,
        "voorraad_na": product["aantal"],
        "opmerking": opmerking,
    })
    opslag.bewaar("mutaties", mutaties)


@app.route("/")
def index():
    producten = opslag.laad("producten")
    zoekterm = request.args.get("q", "").strip().lower()
    alleen_laag = request.args.get("laag") == "1"

    getoond = [
        p for p in producten
        if (not zoekterm or zoekterm in p["naam"].lower() or zoekterm in p["categorie"].lower())
        and (not alleen_laag or p["aantal"] <= p["minimum"])
    ]
    getoond.sort(key=lambda p: p["naam"].lower())

    return render_template(
        "index.html",
        producten=getoond,
        zoekterm=request.args.get("q", ""),
        alleen_laag=alleen_laag,
        totaal_producten=len(producten),
        totaal_stuks=sum(p["aantal"] for p in producten),
        totaal_waarde=sum(p["aantal"] * p["prijs"] for p in producten),
        aantal_laag=sum(1 for p in producten if p["aantal"] <= p["minimum"]),
    )


@app.route("/product/nieuw", methods=["GET", "POST"])
def product_nieuw():
    if request.method == "POST":
        gegevens, fouten = lees_formulier(request.form)
        if not fouten:
            with opslag.slot():
                producten = opslag.laad("producten")
                product = {"id": uuid.uuid4().hex[:8], **gegevens}
                producten.append(product)
                opslag.bewaar("producten", producten)
                if product["aantal"]:
                    log_mutatie(product, "in", product["aantal"], "Beginvoorraad")
            flash(f"{product['naam']} is toegevoegd.", "ok")
            return redirect(url_for("index"))
        for fout in fouten:
            flash(fout, "fout")
        return render_template("product_form.html", product=request.form, nieuw=True), 400
    return render_template("product_form.html", product={}, nieuw=True)


@app.route("/product/<product_id>/bewerken", methods=["GET", "POST"])
def product_bewerken(product_id):
    if request.method == "POST":
        gegevens, fouten = lees_formulier(request.form)
        if not fouten:
            with opslag.slot():
                producten = opslag.laad("producten")
                product = zoek_product(producten, product_id)
                verschil = gegevens["aantal"] - product["aantal"]
                product.update(gegevens)
                opslag.bewaar("producten", producten)
                if verschil:
                    log_mutatie(product, "correctie", verschil, "Aantal aangepast bij bewerken")
            flash(f"{product['naam']} is bijgewerkt.", "ok")
            return redirect(url_for("index"))
        for fout in fouten:
            flash(fout, "fout")
        formulier = {**request.form, "id": product_id}
        return render_template("product_form.html", product=formulier, nieuw=False), 400

    product = zoek_product(opslag.laad("producten"), product_id)
    return render_template("product_form.html", product=product, nieuw=False)


@app.route("/product/<product_id>/verwijderen", methods=["POST"])
def product_verwijderen(product_id):
    with opslag.slot():
        producten = opslag.laad("producten")
        product = zoek_product(producten, product_id)
        producten.remove(product)
        opslag.bewaar("producten", producten)
        if product["aantal"]:
            aantal = product["aantal"]
            product["aantal"] = 0
            log_mutatie(product, "uit", aantal, "Product verwijderd")
    flash(f"{product['naam']} is verwijderd.", "ok")
    return redirect(url_for("index"))


@app.route("/product/<product_id>/mutatie", methods=["POST"])
def product_mutatie(product_id):
    soort = request.form.get("soort")
    try:
        aantal = int(request.form.get("aantal", ""))
    except ValueError:
        aantal = 0

    if soort not in ("in", "uit") or aantal <= 0:
        flash("Vul een aantal groter dan 0 in.", "fout")
        return redirect(url_for("index"))

    with opslag.slot():
        producten = opslag.laad("producten")
        product = zoek_product(producten, product_id)
        if soort == "uit" and aantal > product["aantal"]:
            flash(f"Er zijn maar {product['aantal']} stuks van {product['naam']} op voorraad.", "fout")
            return redirect(url_for("index"))
        product["aantal"] += aantal if soort == "in" else -aantal
        opslag.bewaar("producten", producten)
        log_mutatie(product, soort, aantal, request.form.get("opmerking", "").strip())

    richting = "bijgeboekt" if soort == "in" else "afgeboekt"
    flash(f"{aantal} × {product['naam']} {richting}. Nieuwe voorraad: {product['aantal']}.", "ok")
    return redirect(url_for("index"))


@app.route("/mutaties")
def mutaties():
    lijst = list(reversed(opslag.laad("mutaties")))
    return render_template("mutaties.html", mutaties=lijst)


if __name__ == "__main__":
    app.run(debug=True)

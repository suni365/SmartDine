"""Bounded image uploads, audible kitchen cue and printable test receipts."""
import base64
import io
import math
import struct
import wave
from PIL import Image, ImageOps, UnidentifiedImageError
from pathlib import Path
from functools import lru_cache
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from store import RuleError

def encode_image(raw, max_size=(960,720)):
    if not raw or len(raw)>5*1024*1024:
        raise RuleError("Choose a JPG, PNG or WEBP image up to 5 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.format not in ("JPEG","PNG","WEBP") or img.width*img.height>20_000_000:
                raise ValueError("image format or size")
            img=ImageOps.exif_transpose(img)
            img.thumbnail(max_size)
            rgba=img.convert("RGBA")
            out=Image.new("RGB",rgba.size,"white")
            out.paste(rgba,mask=rgba.getchannel("A"))
            buf=io.BytesIO()
            out.save(buf,format="JPEG",quality=82,optimize=True)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except (ValueError,OSError,UnidentifiedImageError,Image.DecompressionBombError):
        raise RuleError("This image could not be read. Use a valid JPG, PNG or WEBP under 20 megapixels.") from None

def chime(service=False):
    buf=io.BytesIO()
    rate=16000
    with wave.open(buf,"wb") as w:
        w.setparams((1,2,rate,0,"NONE","not compressed"))
        for hz in ((1040,780,1040) if service else (660,880)):
            frames=[]
            for i in range(int(rate*.20)):
                envelope=min(1,i/160,(rate*.20-i)/400)
                frames.append(struct.pack("<h",int(7000*envelope*math.sin(2*math.pi*hz*i/rate))))
            w.writeframes(b"".join(frames)+b"\x00\x00"*800)
    return buf.getvalue()

def instruction_groups(item):
    """Grouped quantities with the same nonempty instruction (one per portion)."""
    grouped={}
    for note in item.get("instructions",[]):
        if note:
            grouped[note]=grouped.get(note,0)+1
    return [(qty,note) for note,qty in grouped.items()]

def receipt_pdf(order, restaurant):
    buf=io.BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=A4,rightMargin=40,leftMargin=40,topMargin=40,bottomMargin=40)
    styles=getSampleStyleSheet()
    def p(value,style="BodyText"):
        return Paragraph(escape(str(value)),styles[style])
    def money(paise):
        return f"INR {paise/100:,.2f}"
    story=[p(restaurant,"Title"),p("SMART DINE | SIMULATED PAYMENT RECEIPT","Heading2"),
           p(f"{'Pickup' if order.get('order_type')=='TAKEAWAY' else 'Table'}: {order['label']} | Order: #{order['id'][:8].upper()}"),
           p(f"Business date: {order.get('business_date') or '-'}"),Spacer(1,12)]
    rows=[[p("Dish"),p("Qty"),p("Unit price"),p("Amount")]]
    for item in order["items"]:
        rows.append([p(item["name"]),p(item["qty"]),p(money(item["unit_paise"])),p(money(item["qty"]*item["unit_paise"]))])
        for qty,note in instruction_groups(item):
            rows.append([p(f"Preference ({qty} portion(s)): {note}"),"","",""])
    table=Table(rows,colWidths=[225,45,90,90],repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#CDEAE2")),("VALIGN",(0,0),(-1,-1),"TOP"),("LINEBELOW",(0,0),(-1,-1),.4,colors.lightgrey),("TOPPADDING",(0,0),(-1,-1),8),("BOTTOMPADDING",(0,0),(-1,-1),8)]))
    story += [table,Spacer(1,12),p("Total: "+money(order["total_paise"]),"Heading2"),p("Test reference: "+str(order.get("payment_ref") or "-")),p("SIMULATION ONLY — NOT A TAX INVOICE. No real money collected.")]
    doc.build(story)
    return buf.getvalue()


DEMO_MENU_PHOTOS={
    "paneer tikka":"paneer-tikka", "crispy gobi":"crispy-gobi",
    "kerala chicken curry":"kerala-chicken-curry", "malabar biryani":"malabar-biryani",
    "veg fried rice":"veg-fried-rice", "appam":"appam",
    "fresh lime soda":"fresh-lime-soda", "chocolate brownie":"chocolate-brownie",
}

@lru_cache(maxsize=8)
def _demo_photo(slug):
    try:
        return base64.b64encode((Path(__file__).parent/"assets"/"menu"/(slug+".jpg")).read_bytes()).decode("ascii")
    except OSError:
        return ""

def menu_photo(item):
    """Prefer stored, validated restaurant photo; otherwise local demo asset."""
    uploaded=item.get("image_b64")
    if uploaded:
        try:
            raw=base64.b64decode(uploaded,validate=True)
            with Image.open(io.BytesIO(raw)) as img:
                if img.format=="JPEG":
                    img.verify()
                    return uploaded,False
        except (ValueError,OSError,TypeError):
            pass
    slug=DEMO_MENU_PHOTOS.get(item["name"].strip().lower())
    data=_demo_photo(slug) if slug else ""
    return data,bool(data)
